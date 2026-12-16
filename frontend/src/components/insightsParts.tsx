// 16-Dec: the pieces the Manufacturing insights tabs share: the states of a reply (loading, failed, not generated yet,
// the server's own error) under the synthetic notice, the REAL / SYNTHETIC badge, the "How it is worked out" box of a
// number, simple horizontal bars (plain blocks - no chart library) and a table of any rows the server sends.
// Theme colour names only (light + dark).
import { Database, FlaskConical } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import type { BreakdownRow, InsightsBase, RealOrSynthetic } from '../insightsTypes'
import { NOTE, num } from './costShared'
import { DemoReplyState, type ReplyStateOf, SyntheticNotice } from './demoParts'
import { kindOf, nameOf } from './insightsData'
import { inr, percent } from './productionData'
import { type Column, RowsTable } from './productionParts'

const SYNTHETIC_TEXT = 'The production thread behind these numbers (orders, operations, lots, purchasing, shipments and '
  + 'standard costs) is generated demo data - not real data of any company. Each number says if it is REAL or SYNTHETIC.'

/** The synthetic notice, then the states of a reply; children only for a ready reply. */
export function InsightsState<T extends InsightsBase>({ state, label, notReadyTitle, children }:
  { state: ReplyStateOf<T>; label: string; notReadyTitle: string; children: (reply: T) => ReactNode }) {
  const reply = state.value ?? state.last
  return (
    <>
      <SyntheticNotice note={reply?.note} fallback={SYNTHETIC_TEXT} />
      <DemoReplyState state={state} label={label} notReadyTitle={notReadyTitle}>{children}</DemoReplyState>
    </>
  )
}

const MARK = 'inline-flex items-center gap-1 rounded-md border px-1.5 py-px text-[11px] font-bold tracking-[.08em] whitespace-nowrap'

/** REAL (green) or SYNTHETIC (amber) - the word says it, not only the colour; 'real + synthetic' shows both. */
export function BasisBadge({ basis }: { basis: RealOrSynthetic | null | undefined }) {
  const text = (basis ?? '').toLowerCase()
  const real = text.includes('real')
  const synthetic = text.includes('synthetic') || text.includes('simulated') || !real
  return (
    <span className="inline-flex flex-wrap items-center gap-1" data-basis={real && synthetic ? 'mixed' : real ? 'real' : 'synthetic'}>
      {real && (
        <span className={cn(MARK, 'border-success/40 bg-success-soft text-success')} data-basis-mark="real">
          <Database aria-hidden="true" className="size-3" />REAL
        </span>
      )}
      {synthetic && (
        <span className={cn(MARK, 'border-warning/60 bg-card text-warning')} data-basis-mark="synthetic">
          <FlaskConical aria-hidden="true" className="size-3" />SYNTHETIC
        </span>
      )}
    </span>
  )
}

/** "How it is worked out": the formula, the source tables, when it changes and REAL / SYNTHETIC. Closed at first. */
export function HowWorkedOut({ formula, sourceTables, refreshPoint, basis, title = 'How it is worked out' }:
  { formula: string; sourceTables: string[]; refreshPoint: string; basis: RealOrSynthetic; title?: string }) {
  return (
    <details className="group rounded-lg border border-border bg-muted/40 px-3 py-2 text-[12.5px]" data-how="">
      <summary className="cursor-pointer font-medium text-primary select-none focus-visible:outline-2 focus-visible:outline-ring">
        {title}
      </summary>
      <dl className="m-0 mt-2 flex flex-col gap-2">
        <div>
          <dt className="font-semibold text-heading">Formula</dt>
          <dd className="m-0 leading-relaxed text-foreground" data-formula="">{formula}</dd>
        </div>
        <div>
          <dt className="font-semibold text-heading">Source tables</dt>
          <dd className="m-0" data-sources="">
            <ul className="m-0 flex list-none flex-wrap gap-1 p-0" aria-label="Source tables">
              {sourceTables.map((t) => (
                <li key={t}><code className="rounded bg-muted px-1.5 py-0.5 text-[11.5px] text-foreground">{t}</code></li>
              ))}
            </ul>
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-heading">Refreshed</dt>
          <dd className="m-0 leading-relaxed text-foreground" data-refresh="">{refreshPoint}</dd>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <dt className="font-semibold text-heading">Data</dt>
          <dd className="m-0"><BasisBadge basis={basis} /></dd>
        </div>
      </dl>
    </details>
  )
}

/** A value of a key the server sends, by its name: money, a percentage, a number, a list, yes / no or text. */
export function valueText(key: string, value: unknown): string {
  if (value === null || value === undefined || value === '') return '-'
  if (Array.isArray(value)) return value.length ? value.join(', ') : '-'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'number') {
    const kind = kindOf(key)
    if (kind === 'inr') return inr(value)
    if (kind === 'pct') return percent(value)
    return num(value, 2)
  }
  return String(value)
}

/** Any rows of the server as a table: a column per key (the keys of every row, in their order), the first rows only. */
export function AnyRowsTable({ label, rows, limit = 8, skip = [] }:
  { label: string; rows: BreakdownRow[]; limit?: number; skip?: string[] }) {
  if (!rows.length) return <p className={NOTE}>No rows.</p>
  const keys: string[] = []
  for (const row of rows) for (const key of Object.keys(row)) if (!keys.includes(key) && !skip.includes(key)) keys.push(key)
  const columns: Column<BreakdownRow>[] = keys.map((key) => ({
    head: nameOf(key),
    num: rows.some((r) => typeof r[key] === 'number'),
    cell: (row) => valueText(key, row[key]),
  }))
  return <RowsTable label={label} columns={columns} rows={rows} rowKey={(row) => JSON.stringify(row)} limit={limit} />
}

export interface BarRow {
  key: string
  label: string
  a: number | null // the first bar (planned)
  b: number | null // the second bar (actual)
}

/** Simple horizontal bars: per row two bars (a, b) against the largest value of all rows. The numbers are in the
 *  table beside it, so the bars are only a picture. */
export function PairBars({ label, rows, aName, bName }: { label: string; rows: BarRow[]; aName: string; bName: string }) {
  const max = Math.max(0, ...rows.flatMap((r) => [r.a ?? 0, r.b ?? 0]))
  const width = (v: number | null) => (max > 0 && v && v > 0 ? `${Math.max(0.5, (v / max) * 100)}%` : '0%')
  return (
    <figure className="m-0 flex min-w-0 flex-col gap-2" aria-label={label} data-bars="">
      <figcaption className="flex flex-wrap items-center gap-3 text-[12px] text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span aria-hidden="true" className="inline-block size-2.5 rounded-sm bg-muted-foreground/45" />{aName}</span>
        <span className="inline-flex items-center gap-1.5"><span aria-hidden="true" className="inline-block size-2.5 rounded-sm bg-primary" />{bName}</span>
      </figcaption>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {rows.map((r) => (
          <li key={r.key} className="grid grid-cols-[minmax(110px,190px)_1fr] items-center gap-x-3 text-[12px] max-[520px]:grid-cols-1" data-bar={r.key}>
            <span className="truncate text-foreground" title={r.label}>{r.label}</span>
            <span className="flex min-w-0 flex-col gap-0.5">
              <span className="flex items-center gap-2">
                <span className="h-2.5 rounded-sm bg-muted-foreground/45" style={{ width: width(r.a) }} />
                <span className="text-[11px] whitespace-nowrap text-muted-foreground tabular-nums">{inr(r.a)}</span>
              </span>
              <span className="flex items-center gap-2">
                <span className="h-2.5 rounded-sm bg-primary" style={{ width: width(r.b) }} />
                <span className="text-[11px] whitespace-nowrap text-foreground tabular-nums">{inr(r.b)}</span>
              </span>
            </span>
          </li>
        ))}
      </ul>
    </figure>
  )
}

/** One share as a thin bar (0 - 100 %), e.g. the freight coverage. */
export function ShareBar({ pct, label }: { pct: number | null | undefined; label: string }) {
  const value = Number.isFinite(pct) ? Math.min(100, Math.max(0, pct as number)) : 0
  return (
    <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={value}
      className="h-2 w-full overflow-hidden rounded-full bg-muted">
      <div className="h-full rounded-full bg-success" style={{ width: `${value}%` }} />
    </div>
  )
}

/** A small label: value list. */
export function Facts({ items, label }: { items: [string, ReactNode][]; label?: string }) {
  return (
    <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-[12.5px]" aria-label={label}>
      {items.map(([name, value]) => (
        <div key={name} className="contents">
          <dt className="text-muted-foreground">{name}</dt>
          <dd className="m-0 text-foreground tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  )
}
