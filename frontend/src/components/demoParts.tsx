// 15-Dec: the pieces the Bill of materials page and the Supply page share: the "Simulated / synthetic demo data"
// notice (with the reply's own note), the "not generated yet" card (its text and the command), the loading / error /
// not-ready states of a reply, a section card, the reconciliation checks (OK / failed / not checked), the supply path
// names and the supply-policy badge. Theme colour names only (light + dark).
import { CircleCheck, CircleHelp, CircleX, FlaskConical, type LucideIcon, SquareTerminal } from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { SupplyPathKey } from '../bomTypes'
import { ErrorBox, NOTE, num } from './costShared'

/** The parts of a reply these states need (both the BOM and the supply replies have them). */
export interface DemoBase {
  ready: boolean
  error: string | null
  note: string
  not_ready: { text: string; command: string; missing_tables: string[]; missing_columns?: string[] } | null
}

export const SYNTHETIC_TITLE = 'Simulated / synthetic demo data'

/** The notice on every view: the data is generated demo data, in the reply's own words when there is one. */
export function SyntheticNotice({ note, fallback }: { note?: string | null; fallback: string }) {
  return (
    <div role="note" aria-label={SYNTHETIC_TITLE} data-synthetic-notice=""
      className="flex items-start gap-3 rounded-xl border border-warning/35 bg-warning-soft px-4 py-3 max-[760px]:px-3.5">
      <FlaskConical aria-hidden="true" className="mt-0.5 size-5 flex-none text-warning" />
      <div className="flex min-w-0 flex-col gap-1 text-[13px] leading-relaxed text-foreground">
        <span className="text-[15px] font-semibold text-heading">{SYNTHETIC_TITLE}</span>
        <span data-reply-note="">{note || fallback}</span>
      </div>
    </div>
  )
}

/** ready false: the demo tables are not generated yet - the server's text, the command and what is missing. */
export function DemoNotReady({ notReady, title }: { notReady: DemoBase['not_ready']; title: string }) {
  return (
    <Card className="flex items-start gap-3 px-5 py-5 max-[760px]:px-3.5" data-demo-not-ready="">
      <span aria-hidden="true" className="flex size-10 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
        <SquareTerminal className="size-5" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <h2 className="m-0 text-[15px] font-semibold text-heading">{title}</h2>
        <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
          {notReady?.text || 'The demo tables are not in the database yet, so there is nothing to show.'}
        </p>
        {notReady?.command && (
          <p className="m-0 text-[13px] text-foreground">
            An admin makes them with <code className="rounded bg-muted px-1.5 py-0.5 text-[12.5px]" data-command="">{notReady.command}</code>.
          </p>
        )}
        {!!notReady?.missing_tables?.length && <p className={NOTE}>Missing tables: {notReady.missing_tables.join(', ')}</p>}
        {!!notReady?.missing_columns?.length && <p className={NOTE}>Missing columns: {notReady.missing_columns.join(', ')}</p>}
      </div>
    </Card>
  )
}

export interface ReplyStateOf<T> { value: T | null; last: T | null; busy: boolean; error: string; retry: () => void }

/** The states of a reply before its numbers: loading, a failure (with Try again), not generated yet, the server's
 *  own error. children only for a ready reply; the reply before stays (dimmed) while the next one loads. */
export function DemoReplyState<T extends DemoBase>({ state, label, notReadyTitle, children }:
  { state: ReplyStateOf<T>; label: string; notReadyTitle: string; children: (reply: T) => ReactNode }) {
  if (state.error) {
    return <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={state.retry}>Try again</Button>}>{state.error}</ErrorBox>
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
  if (!reply.ready) return reply.error ? <ErrorBox>{reply.error}</ErrorBox> : <DemoNotReady notReady={reply.not_ready} title={notReadyTitle} />
  return (
    <div className={cn('flex min-w-0 flex-col gap-4 transition-opacity', state.busy && 'opacity-60')} aria-busy={state.busy || undefined}>
      {reply.error && <ErrorBox>{reply.error}</ErrorBox>}
      {children(reply)}
    </div>
  )
}

/** A section card: an icon, the title, a short note and its content. id: the section's address on the page. */
export function DemoPanel({ id, icon: Icon, title, note, aside, children }:
  { id: string; icon: LucideIcon; title: string; note?: ReactNode; aside?: ReactNode; children: ReactNode }) {
  return (
    <Card className="flex min-w-0 scroll-mt-4 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5" id={id} tabIndex={-1}>
      <section aria-labelledby={`${id}-title`} data-demo-panel={id} className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
          <span aria-hidden="true" className="flex size-9 flex-none items-center justify-center rounded-full bg-primary-soft text-primary">
            <Icon className="size-[18px]" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 id={`${id}-title`} className="m-0 text-[15px] leading-snug font-semibold text-heading">{title}</h2>
            {note && <div className={NOTE}>{note}</div>}
          </div>
          {aside}
        </div>
        {children}
      </section>
    </Card>
  )
}

/** Moves to a section of the page (and puts the keyboard there). No scrolling in the tests' browser: only the focus. */
export function goToSection(id: string) {
  const target = document.getElementById(id)
  if (!target) return
  target.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  target.focus({ preventScroll: true })
}

export type CheckState = 'ok' | 'failed' | 'not_checked'

/** A check: OK, failed, or not checked (ok null: it could not be made; nothing to check). */
export function checkState(check: { ok: boolean | null; checked?: number }): CheckState {
  if (check.ok === null || check.ok === undefined || check.checked === 0) return 'not_checked'
  return check.ok ? 'ok' : 'failed'
}

const CHECK_LOOK: Record<CheckState, { name: string; icon: LucideIcon; tone: string }> = {
  ok: { name: 'OK', icon: CircleCheck, tone: 'text-success' },
  failed: { name: 'Failed', icon: CircleX, tone: 'text-destructive' },
  not_checked: { name: 'Not checked', icon: CircleHelp, tone: 'text-muted-foreground' },
}

/** The reconciliation checks: each with OK / Failed / Not checked, its counts and what it compared. */
export function CheckList({ label, checks }: {
  label: string
  checks: { key: string; label: string; ok: boolean | null; checked?: number; problems?: number; detail: string | null }[]
}) {
  if (!checks.length) return <p className={NOTE}>No checks in this reply.</p>
  const states = checks.map(checkState)
  const count = (s: CheckState) => states.filter((x) => x === s).length
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <p className="m-0 text-[13px] text-foreground" data-check-summary="">
        {count('ok')} OK · {count('failed')} failed · {count('not_checked')} not checked
      </p>
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label={label}>
        {checks.map((c, i) => {
          const look = CHECK_LOOK[states[i]]
          const Icon = look.icon
          return (
            <li key={c.key} data-check={c.key} data-check-state={states[i]}
              className="flex min-w-0 items-start gap-2.5 rounded-lg border border-border bg-card px-3 py-2 text-[13px]">
              <Icon aria-hidden="true" className={cn('mt-0.5 size-4 flex-none', look.tone)} />
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="font-medium text-heading">{c.label}</span>
                {c.detail && <span className={NOTE}>{c.detail}</span>}
              </div>
              <span className="flex flex-none flex-col items-end gap-0.5">
                <span className={cn('text-[12px] font-semibold', look.tone)}>{look.name}</span>
                {c.checked != null && (
                  <span className="text-[11.5px] text-muted-foreground tabular-nums">
                    {num(c.checked, 0)} checked{c.problems ? `, ${num(c.problems, 0)} problems` : ''}
                  </span>
                )}
              </span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** The three supply paths in plain words (the server's own names are the supply policies). */
export const PATHS: { key: SupplyPathKey; name: string; policy: string }[] = [
  { key: 'buy', name: 'Buy completed part', policy: 'Buy' },
  { key: 'outside_process', name: 'Our material for outside processing', policy: 'Buy + outside process' },
  { key: 'direct', name: 'Direct delivery to subcontractor', policy: 'Buy, direct to subcontractor' },
]

export const pathName = (key: string | null | undefined) => PATHS.find((p) => p.key === key)?.name ?? (key || '-')
export const isPathKey = (text: string): text is SupplyPathKey => PATHS.some((p) => p.key === text)

/** The supply policy of an item as a small badge (Make / Assemble / Buy / the two outside paths). */
export function PolicyBadge({ policy }: { policy: string | null | undefined }) {
  if (!policy) return <span className="text-muted-foreground">-</span>
  const variant = policy === 'Buy' ? 'info'
    : policy === 'Buy + outside process' ? 'warning'
      : policy === 'Buy, direct to subcontractor' ? 'outline'
        : 'secondary'
  return <Badge variant={variant} data-policy={policy}>{policy}</Badge>
}

/** A date or time as the server sent it, shorter: '2024-05-27T13:55:00' -> '2024-05-27 13:55'. */
export function when(text: string | null | undefined): string {
  if (!text) return '-'
  return text.replace('T', ' ').replace(/(\d{2}:\d{2}):\d{2}$/, '$1').replace(/ 00:00$/, '')
}
