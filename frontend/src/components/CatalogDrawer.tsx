// 21-Dec: the Data Catalog's side drawers (CatalogPage.tsx): a data quality rule (its last result, its result
// history and - for a failed rule - the failed records the catalog keeps) and a table (its description, columns, dbt
// SQL and rules, and "Show its lineage"). A rule on a table also offers "Show end-to-end lineage" (the page's column
// lineage of that table, failed columns in red). Read-only (catalogApi.ts). The drawer is a dialog on the right: Escape, the
// close button or a click beside it closes it (Escape inside the page assistant's panel only closes that panel).
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import {
  CircleCheck, CircleDashed, CircleSlash, CircleX, Clock, Network, X,
} from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { catalogApi } from '../catalogApi'
import type { CatalogRuleDetail, CatalogTableDetail, RuleStatus } from '../catalogTypes'
import { LAYER_TEXT, STATUS_TEXT, STATUS_VARIANT, whenText } from './catalogData'
import { CAPTION, Empty, ErrorBox, NOTE, count } from './maintenanceParts'

const STATUS_ICON: Record<RuleStatus, typeof CircleCheck> = {
  passed: CircleCheck, failed: CircleX, aborted: CircleSlash, queued: Clock, not_run: CircleDashed,
}

/** A rule's status: an icon AND its word (colour is never the only sign). */
export function StatusBadge({ status }: { status: RuleStatus }) {
  const Icon = STATUS_ICON[status] ?? CircleDashed
  return (
    <Badge variant={STATUS_VARIANT[status] ?? 'secondary'} data-rule-status={status}>
      <Icon aria-hidden="true" />{STATUS_TEXT[status] ?? status}
    </Badge>
  )
}

function Drawer({ title, sub, onClose, children }: { title: string; sub?: ReactNode; onClose: () => void; children: ReactNode }) {
  return (
    <AlertDialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose() }}>
      <AlertDialogPrimitive.Portal>
        <AlertDialogPrimitive.Overlay className="ui-scope fixed inset-0 z-[80] bg-overlay data-[state=open]:animate-in data-[state=open]:fade-in-0" />
        <AlertDialogPrimitive.Content role="dialog" aria-describedby={undefined} data-catalog-drawer=""
          onEscapeKeyDown={(e) => { if ((e.target as HTMLElement | null)?.closest?.('[data-page-help-panel]')) e.preventDefault() }}
          onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
          className="ui-scope fixed inset-0 z-[81] flex justify-end">
          <div className="flex h-full w-[min(760px,100%)] flex-col border-l border-border bg-card text-card-foreground shadow-2xl motion-safe:animate-in motion-safe:slide-in-from-right-8">
            <div className="flex items-start gap-3 border-b border-border px-5 py-4 max-[560px]:px-3.5">
              <div className="min-w-0 flex-1">
                <AlertDialogPrimitive.Title className="m-0 text-[17px] leading-tight font-semibold text-heading [overflow-wrap:anywhere]">{title}</AlertDialogPrimitive.Title>
                {sub && <div className={cn(NOTE, 'mt-1 [overflow-wrap:anywhere]')}>{sub}</div>}
              </div>
              <Button type="button" variant="outline" size="icon-sm" aria-label="Close" title="Close" onClick={onClose}>
                <X aria-hidden="true" />
              </Button>
            </div>
            <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-5 py-4 max-[560px]:px-3.5">{children}</div>
          </div>
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
  )
}

function Loading() {
  return (
    <>
      <span className="sr-only" role="status">Loading…</span>
      <div className="flex flex-col gap-3" aria-hidden="true">
        <Skeleton className="h-16 w-full rounded-lg" />
        <Skeleton className="h-40 w-full rounded-lg" />
      </div>
    </>
  )
}

function Section({ title, children, label }: { title: string; children: ReactNode; label?: string }) {
  return (
    <section aria-label={label ?? title} className="flex min-w-0 flex-col gap-2">
      <h3 className={cn(CAPTION, 'm-0')}>{title}</h3>
      {children}
    </section>
  )
}

/** Reads one reply for the drawer: [reply, error, retry]. */
function useRead<T>(read: () => Promise<T>, key: string): [T | null, string, () => void] {
  const [reply, setReply] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let gone = false
    setReply(null)
    setError('')
    read()
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The catalog could not be read - please try again.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- read is made from key
  }, [key, tries])
  return [reply, error, () => setTries((n) => n + 1)]
}

// ------------------------------------------------------------------------------------------------ a rule
export function RuleDrawer({ fqn, title, onClose, onLineage }:
  { fqn: string; title: string; onClose: () => void; onLineage?: (tableFqn: string) => void }) {
  const [reply, error, retry] = useRead<CatalogRuleDetail>(() => catalogApi.rule(fqn), fqn)
  const rule = reply?.rule
  return (
    <Drawer title={rule?.title || title} onClose={onClose}
      sub={rule ? `${rule.table_name}${rule.column ? ` · ${rule.column}` : ''}${rule.test_type ? ` · ${rule.test_type}` : ''}` : undefined}>
      {error ? <ErrorBox onRetry={retry}>{error}</ErrorBox>
        : !reply ? <Loading />
        : !reply.connected || !rule ? <Empty>{reply.error || 'Data unavailable - the catalog sent no details for this rule.'}</Empty>
        : (
          <>
            <Section title="Last result">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={rule.status} />
                <span className="text-[13px] text-muted-foreground">{rule.last_run ? `Run ${whenText(rule.last_run)}` : 'Not run yet'}</span>
                {rule.failed_rows != null && <span className="text-[13px] text-muted-foreground">· {count(rule.failed_rows)} failed rows</span>}
                {onLineage && rule.table && (
                  <Button type="button" variant="outline" size="sm" className="ml-auto" onClick={() => onLineage(rule.table)}>
                    <Network aria-hidden="true" />Show end-to-end lineage
                  </Button>
                )}
              </div>
              {rule.message && <p className="m-0 text-[13.5px] leading-relaxed text-heading" data-rule-message="">{rule.message}</p>}
              {rule.description && <p className={cn(NOTE, 'm-0')}>{rule.description}</p>}
            </Section>
            <Section title="History">
              {reply.history.length ? (
                <>
                  <div className="flex flex-wrap gap-1" aria-hidden="true">
                    {[...reply.history].reverse().map((run, i) => (
                      <span key={i} title={`${whenText(run.at)}: ${STATUS_TEXT[run.status]}`}
                        className={cn('size-3 rounded-sm', run.status === 'passed' ? 'bg-success' : run.status === 'failed' ? 'bg-destructive' : 'bg-muted-foreground/40')} />
                    ))}
                  </div>
                  <ul className="m-0 flex list-none flex-col gap-1.5 p-0" data-rule-history="">
                    {reply.history.slice(0, 12).map((run, i) => (
                      <li key={i} className="flex flex-wrap items-center gap-2 text-[13px]">
                        <StatusBadge status={run.status} />
                        <span className="text-muted-foreground">{whenText(run.at)}</span>
                        {run.failed_rows != null && <span className="text-muted-foreground">· {count(run.failed_rows)} failed rows</span>}
                        {run.message && <span className="min-w-0 basis-full text-[12.5px] text-heading [overflow-wrap:anywhere]">{run.message}</span>}
                      </li>
                    ))}
                  </ul>
                </>
              ) : <Empty>No earlier results in the last 180 days.</Empty>}
            </Section>
            {rule.status === 'failed' && (
              <Section title="Failed records">
                {reply.failed_records.note ? <Empty>{reply.failed_records.note}</Empty>
                  : reply.failed_records.rows.length ? (
                    <>
                      <Table containerClassName="max-h-[360px] rounded-lg border border-border" data-failed-records="">
                        <TableHeader>
                          <TableRow>{reply.failed_records.columns.map((c) => <TableHead key={c}>{c}</TableHead>)}</TableRow>
                        </TableHeader>
                        <TableBody>
                          {reply.failed_records.rows.map((row, i) => (
                            <TableRow key={i}>{row.map((cell, j) => <TableCell key={j}>{cell}</TableCell>)}</TableRow>
                          ))}
                        </TableBody>
                      </Table>
                      <p className={cn(NOTE, 'm-0')}>The first {reply.failed_records.rows.length} failed records the catalog keeps.</p>
                    </>
                  ) : <Empty>The catalog keeps no failed records for this rule.</Empty>}
              </Section>
            )}
          </>
        )}
    </Drawer>
  )
}

// ------------------------------------------------------------------------------------------------ a table
export function TableDrawer({ fqn, name, onClose, onLineage, onRule }:
  { fqn: string; name: string; onClose: () => void; onLineage: (fqn: string) => void; onRule: (fqn: string, title: string) => void }) {
  const [reply, error, retry] = useRead<CatalogTableDetail>(() => catalogApi.table(fqn), fqn)
  const table = reply?.table
  return (
    <Drawer title={table?.name || name} onClose={onClose} sub={table ? table.fqn : undefined}>
      {error ? <ErrorBox onRetry={retry}>{error}</ErrorBox>
        : !reply ? <Loading />
        : !reply.connected || !table ? <Empty>{reply.error || 'Data unavailable - the catalog sent no details for this table.'}</Empty>
        : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline" data-layer={table.layer}>{LAYER_TEXT[table.layer]}</Badge>
              <span className="text-[13px] text-muted-foreground">{count(table.columns.length)} columns</span>
              {table.owners.length > 0 && <span className="text-[13px] text-muted-foreground">· Owner {table.owners.join(', ')}</span>}
              <Button type="button" variant="outline" size="sm" className="ml-auto" onClick={() => onLineage(table.fqn)}>
                <Network aria-hidden="true" />Show its lineage
              </Button>
            </div>
            <Section title="Description">
              {table.description ? <p className="m-0 text-[13.5px] leading-relaxed text-heading">{table.description}</p>
                : <Empty>Data unavailable - the catalog has no description for this table.</Empty>}
            </Section>
            <Section title="Columns">
              {table.columns.length ? (
                <Table containerClassName="max-h-[380px] rounded-lg border border-border" data-table-columns="">
                  <TableHeader>
                    <TableRow><TableHead>Column</TableHead><TableHead>Type</TableHead><TableHead>Description</TableHead></TableRow>
                  </TableHeader>
                  <TableBody>
                    {table.columns.map((c) => (
                      <TableRow key={c.name}>
                        <TableCell className="font-medium">{c.name}</TableCell>
                        <TableCell>{c.data_type}</TableCell>
                        <TableCell className="whitespace-normal">{c.description || '-'}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              ) : <Empty>Data unavailable - the catalog lists no columns for this table.</Empty>}
            </Section>
            <Section title={table.sql?.model_type ? `SQL (${table.sql.model_type})` : 'SQL'}>
              {table.sql ? (
                <>
                  {table.sql.path && <span className="text-[12px] text-muted-foreground">{table.sql.path}</span>}
                  <pre className="m-0 max-h-[320px] overflow-auto rounded-lg border border-border bg-muted px-3 py-2.5 text-[12px] leading-relaxed whitespace-pre-wrap" data-table-sql="">
                    <code>{table.sql.sql || table.sql.raw_sql}</code>
                  </pre>
                </>
              ) : <Empty>Data unavailable - the catalog keeps no SQL for this table.</Empty>}
            </Section>
            <Section title="Data quality rules">
              {table.rules.length ? (
                <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
                  {table.rules.map((r) => (
                    <li key={r.fqn}>
                      <button type="button" onClick={() => onRule(r.fqn, r.title)}
                        className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left text-[13px] hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
                        <StatusBadge status={r.status} />
                        <span className="min-w-0 flex-1 truncate font-medium text-heading">{r.title}</span>
                        <span className="text-muted-foreground">{r.column || 'table'}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : <Empty>No data quality rules on this table.</Empty>}
            </Section>
          </>
        )}
    </Drawer>
  )
}
