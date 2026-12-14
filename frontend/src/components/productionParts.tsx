// 14-Dec: the pieces the Production page's tabs share: the SIMULATED banner and the REAL mark, the "not generated
// yet" card (with the command), the read-once hook of a tab, a tile, a signed variance and the lazy bar chart.
// Theme colour names only (light + dark).
import { CircleCheck, Database, FlaskConical, type LucideIcon, SquareTerminal } from 'lucide-react'
import { Suspense, lazy, type ReactNode, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import type { ProductionChartProps } from '../charts/ProductionChart'
import type { ProductionBase, ProductionNotReady } from '../productionTypes'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { CAPTION, ErrorBox, NOTE, NUM } from './costShared'
import { signed, toneOf } from './productionData'

const ProductionChart = lazy(() => import('../charts/ProductionChart'))

/** The banner on every view of the simulated records, in the server's words when it sent them. */
export function SimulatedBanner({ note }: { note?: string | null }) {
  return (
    <div role="note" aria-label="Simulated production records" data-production-simulated=""
      className="flex items-start gap-3 rounded-xl border border-warning/35 bg-warning-soft px-4 py-3 max-[760px]:px-3.5">
      <FlaskConical aria-hidden="true" className="mt-0.5 size-5 flex-none text-warning" />
      <div className="flex min-w-0 flex-col gap-1 text-[13px] leading-relaxed text-foreground">
        <span className="text-[15px] font-semibold text-heading">Simulated production records (demo)</span>
        <span>
          {note || 'The production orders, routes, lots, material issues, operations, inspections and non-conformances '
            + 'are generated demo records. Only each finished-product order\'s quantity and date come from a real '
            + 'finished-goods receipt line (SI).'}
        </span>
      </div>
    </div>
  )
}

/** The mark of a part that is REAL data (the stock ledger), not simulated. */
export function RealMark() {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-success/40 bg-success-soft px-1.5 py-px text-[11px] font-bold tracking-[.08em] text-success"
      data-real-mark="">
      <Database aria-hidden="true" className="size-3" />REAL DATA
    </span>
  )
}

/** The mark of a part that is simulated. */
export function SimulatedMark() {
  return (
    <span className="inline-flex rounded-md border border-warning/60 bg-card px-1.5 py-px text-[11px] font-bold tracking-[.08em] text-warning"
      data-simulated-mark="">
      SIMULATED
    </span>
  )
}

/** ready false: the records are not generated yet - what is missing and the command that makes them. */
export function NotReady({ notReady }: { notReady: ProductionNotReady | null }) {
  return (
    <Card className="flex items-start gap-3 px-5 py-5 max-[760px]:px-3.5" data-production-not-ready="">
      <span aria-hidden="true" className="flex size-10 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
        <SquareTerminal className="size-5" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <h2 className="m-0 text-[15px] font-semibold text-heading">The production records are not generated yet</h2>
        <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
          {notReady?.text || 'The simulated production tables are not in the database yet, so there is nothing to show.'}
        </p>
        {notReady?.command && (
          <p className="m-0 text-[13px] text-foreground">
            An admin makes them with <code className="rounded bg-muted px-1.5 py-0.5 text-[12.5px]" data-command="">{notReady.command}</code>
            {notReady.bom_command && (
              <> (after <code className="rounded bg-muted px-1.5 py-0.5 text-[12.5px]" data-bom-command="">{notReady.bom_command}</code>)</>
            )}.
          </p>
        )}
        {!!notReady?.missing_tables?.length && (
          <p className={NOTE}>Missing tables: {notReady.missing_tables.join(', ')}</p>
        )}
      </div>
    </Card>
  )
}

/** A tab's reply: read when the tab (or its filters) change; error = the server's message; retry reads again. */
export function useReply<T>(load: () => Promise<T>, key: string, fallback: string) {
  const [reply, setReply] = useState<{ key: string; value: T } | null>(null)
  const [error, setError] = useState<{ key: string; text: string } | null>(null)
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let gone = false
    setError(null)
    load()
      .then((value) => { if (!gone) setReply({ key, value }) })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        setError({ key, text: problemText(err, fallback) })
      })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load is a new function each render; key says what it reads
  }, [key, tries])
  const value = reply?.key === key ? reply.value : null
  return {
    value, last: reply?.value ?? null, busy: !error && value === null,
    error: error?.key === key ? error.text : '', retry: () => setTries((n) => n + 1),
  }
}

/** The states every tab goes through before its numbers: loading, a failure (with Try again), not generated yet, the
 *  server's own error. children are shown only for a ready reply. */
export function ReplyState<T extends ProductionBase>({ state, label, children }:
  { state: { value: T | null; last: T | null; busy: boolean; error: string; retry: () => void }; label: string; children: (reply: T) => ReactNode }) {
  if (state.error) {
    return (
      <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={state.retry}>Try again</Button>}>{state.error}</ErrorBox>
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
  if (!reply.ready) return reply.error ? <ErrorBox>{reply.error}</ErrorBox> : <NotReady notReady={reply.not_ready} />
  return (
    <div className={cn('flex min-w-0 flex-col gap-4 transition-opacity', state.busy && 'opacity-60')} aria-busy={state.busy || undefined}>
      {reply.error && <ErrorBox>{reply.error}</ErrorBox>}
      {children(reply)}
    </div>
  )
}

/** A number tile: its label, the value and a short line under it. */
export function Tile({ label, value, sub, tone }: { label: string; value: string; sub?: ReactNode; tone?: 'over' | 'under' | 'even' }) {
  return (
    <li className="flex min-w-0 flex-col rounded-xl border border-border bg-card px-4 py-3" data-tile={label}>
      <span className={CAPTION}>{label}</span>
      <span className={cn('mt-1 text-[21px] leading-tight font-semibold tabular-nums',
        tone === 'over' ? 'text-warning' : tone === 'under' ? 'text-success' : 'text-heading')}>{value}</span>
      {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
    </li>
  )
}

export const TILES = 'm-0 grid list-none grid-cols-2 gap-3 p-0 @min-[760px]:grid-cols-3 @min-[1100px]:grid-cols-4 max-[420px]:grid-cols-1'

/** A variance with its sign, amber when over plan and green when under (the text says it too). */
export function Signed({ value, places = 0, suffix = '' }: { value: number | null | undefined; places?: number; suffix?: string }) {
  const tone = toneOf(value)
  return (
    <span className={cn('tabular-nums', tone === 'over' ? 'text-warning' : tone === 'under' ? 'text-success' : 'text-foreground')}
      data-tone={tone}>
      {signed(value, places)}{Number.isFinite(value) ? suffix : ''}
    </span>
  )
}

/** A card of a tab: an icon, the title, a short note and its content. */
export function Panel({ id, icon: Icon, title, note, aside, children }:
  { id: string; icon: LucideIcon; title: string; note?: ReactNode; aside?: ReactNode; children: ReactNode }) {
  return (
    <Card className="flex min-w-0 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5">
      <section aria-labelledby={`production-${id}-title`} data-production-panel={id} className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
          <span aria-hidden="true" className="flex size-9 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
            <Icon className="size-[18px]" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 id={`production-${id}-title`} className="m-0 text-[15px] leading-snug font-semibold text-heading">{title}</h2>
            {note && <div className={NOTE}>{note}</div>}
          </div>
          {aside}
        </div>
        {children}
      </section>
    </Card>
  )
}

/** The bar chart, loaded lazily (ECharts is big). Nothing when there are no categories. */
export function Bars(props: ProductionChartProps) {
  if (!props.categories.length) return null
  return (
    <Suspense fallback={<Skeleton className="h-[240px] w-full rounded-lg" />}>
      <ProductionChart {...props} />
    </Suspense>
  )
}

/** "Nothing here" inside a panel. */
export function Nothing({ children }: { children: ReactNode }) {
  return (
    <p className="m-0 flex items-start gap-2 text-[13px] leading-relaxed text-muted-foreground" data-production-nothing="">
      <CircleCheck aria-hidden="true" className="mt-0.5 size-4 flex-none text-muted-foreground" />
      {children}
    </p>
  )
}

export interface Column<R> {
  head: string
  cell: (row: R) => ReactNode
  num?: boolean
  className?: string
}

/** A table of rows: the first `limit` rows, then "Show all N" (the server sends every row, most important first). */
const LONG_LIST = 200
const MORE_STEP = 100

export function RowsTable<R>({ label, columns, rows, rowKey, limit = 12, rowProps }:
  { label: string; columns: Column<R>[]; rows: R[]; rowKey: (row: R) => string; limit?: number
    rowProps?: (row: R) => Record<string, string> }) {
  // up to LONG_LIST rows: 'Show all' / 'Show the first'; a longer list (14-Dec: thousands of orders of 77 pumps)
  // grows MORE_STEP rows at a time, so the page never draws thousands of rows at once
  const [count, setCount] = useState(limit)
  const long = rows.length > LONG_LIST
  const all = count >= rows.length
  const shown = rows.slice(0, count)
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Table aria-label={label} className="text-[12.5px]" containerClassName="max-h-[560px] rounded-lg border border-border">
        <TableHeader>
          <TableRow>
            {columns.map((c) => <TableHead key={c.head} className={cn(c.num && 'text-right', c.className)}>{c.head}</TableHead>)}
          </TableRow>
        </TableHeader>
        <TableBody>
          {shown.map((row) => (
            <TableRow key={rowKey(row)} {...(rowProps?.(row) ?? {})}>
              {columns.map((c) => (
                <TableCell key={c.head} className={cn(c.num && NUM, c.className)}>{c.cell(row)}</TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {rows.length > limit && (long ? (
        <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground">
          <span className="tabular-nums">Showing {shown.length.toLocaleString('en-IN')} of {rows.length.toLocaleString('en-IN')}</span>
          {!all && (
            <Button type="button" variant="outline" size="xs" onClick={() => setCount((n) => n + MORE_STEP)}>
              Show {Math.min(MORE_STEP, rows.length - count)} more
            </Button>
          )}
          {count > limit && (
            <Button type="button" variant="ghost" size="xs" onClick={() => setCount(limit)}>Show the first {limit}</Button>
          )}
        </div>
      ) : (
        <div>
          <Button type="button" variant="outline" size="xs" onClick={() => setCount(all ? limit : rows.length)} aria-expanded={all}>
            {all ? `Show the first ${limit}` : `Show all ${rows.length}`}
          </Button>
        </div>
      ))}
    </div>
  )
}
