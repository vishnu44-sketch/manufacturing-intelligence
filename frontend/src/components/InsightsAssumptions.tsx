// 16-Dec: the Assumptions tab of the Manufacturing insights page (GET /api/thread/assumptions?area=&status=&q=): the
// register of the project assumptions the synthetic production thread was generated with, with its counts. Area,
// status and the search are filtered by the server; the module (which generator) is filtered here, on the rows it
// sent (the API has no module filter). Every assumption is Unverified until someone approves it. The filters are in
// the address (?tab=assumptions&area=..&status=..&module=..&q=..).
import { BookMarked, Search } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { insightsApi } from '../insightsApi'
import type { AssumptionsRegister } from '../insightsTypes'
import { useRouter } from '../router'
import { LABEL, NOTE, SELECT, num } from './costShared'
import { insightsPath } from './insightsData'
import { InsightsState } from './insightsParts'
import { Nothing, Panel, RowsTable, useReply } from './productionParts'

export interface AssumptionsFilter {
  area: string
  status: string
  module: string
  q: string
}

const goTo = (f: Partial<AssumptionsFilter>) => insightsPath({ tab: 'assumptions', ...f })

export const UNVERIFIED_NOTE = 'Every assumption is Unverified until someone approves it. They are the rules the demo '
  + 'data was made with - not confirmed facts of any company.'

function statusVariant(status: string): 'success' | 'warning' | 'info' | 'destructive' | 'outline' {
  const s = status.toLowerCase()
  if (s === 'approved') return 'success'
  if (s === 'unverified') return 'warning'
  if (s === 'under review') return 'info'
  if (s === 'rejected') return 'destructive'
  return 'outline'
}

function Filters({ filter, reply }: { filter: AssumptionsFilter; reply: AssumptionsRegister | null }) {
  const { navigate } = useRouter()
  const [text, setText] = useState(filter.q)
  const go = (change: Partial<AssumptionsFilter>) => navigate(goTo({ ...filter, ...change }), { replace: true })
  const areas = reply?.areas ?? []
  const statuses = reply?.allowed_statuses ?? []
  const modules = reply?.modules ?? []
  const countOf = (status: string) => reply?.statuses.find((s) => s.status === status)?.count ?? 0
  const any = !!(filter.area || filter.status || filter.module || filter.q)

  function submit(event: FormEvent) {
    event.preventDefault()
    go({ q: text.trim() })
  }

  return (
    <form className="flex flex-wrap items-end gap-3" aria-label="Assumption filters" onSubmit={submit}>
      <label className={cn(LABEL, 'w-[220px]')}>
        Area
        <select className={SELECT} value={filter.area} onChange={(e) => go({ area: e.target.value })}>
          <option value="">All areas</option>
          {filter.area && !areas.some((a) => a.area === filter.area) && <option value={filter.area}>{filter.area}</option>}
          {areas.map((a) => <option key={a.area} value={a.area}>{a.area} ({a.count})</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[180px]')}>
        Status
        <select className={SELECT} value={filter.status} onChange={(e) => go({ status: e.target.value })}>
          <option value="">All statuses</option>
          {filter.status && !statuses.includes(filter.status) && <option value={filter.status}>{filter.status}</option>}
          {statuses.map((s) => <option key={s} value={s}>{s} ({countOf(s)})</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[220px]')}>
        Module
        <select className={SELECT} value={filter.module} onChange={(e) => go({ module: e.target.value })}>
          <option value="">All modules</option>
          {filter.module && !modules.some((m) => m.module === filter.module) && <option value={filter.module}>{filter.module}</option>}
          {modules.map((m) => <option key={m.module} value={m.module}>{m.module} ({m.count})</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[220px]')}>
        Search
        <Input className="h-9" value={text} onChange={(e) => setText(e.target.value)} placeholder="ID, area, statement, source" maxLength={100} />
      </label>
      <Button type="submit" size="sm"><Search aria-hidden="true" />Search</Button>
      {any && (
        <Button type="button" variant="ghost" size="sm" onClick={() => { setText(''); navigate(goTo({}), { replace: true }) }}>
          Clear filters
        </Button>
      )}
    </form>
  )
}

function Register({ reply, filter }: { reply: AssumptionsRegister; filter: AssumptionsFilter }) {
  const rows = filter.module ? reply.assumptions.filter((a) => a.module === filter.module) : reply.assumptions
  return (
    <Panel id="insights-assumptions" icon={BookMarked} title="Assumptions register"
      note={`${num(rows.length, 0)} shown of ${num(reply.total, 0)} assumptions${reply.recorded_at ? ` · recorded for the stock date ${reply.recorded_at}` : ''}.`}>
      <div role="note" className="rounded-lg border border-warning/35 bg-warning-soft px-3 py-2 text-[12.5px] text-foreground" data-unverified-note="">
        {UNVERIFIED_NOTE}
      </div>
      <div className="flex flex-col gap-1.5 text-[12.5px]">
        <ul className="m-0 flex list-none flex-wrap items-center gap-1.5 p-0" aria-label="Count by status">
          {reply.statuses.map((s) => (
            <li key={s.status} data-status-count={s.status}><Badge variant={statusVariant(s.status)}>{s.status}: {num(s.count, 0)}</Badge></li>
          ))}
        </ul>
        <ul className="m-0 flex list-none flex-wrap items-center gap-1.5 p-0" aria-label="Count by module">
          {reply.modules.map((m) => (
            <li key={m.module} data-module-count={m.module}><Badge variant="outline">{m.module}: {num(m.count, 0)}</Badge></li>
          ))}
        </ul>
      </div>
      {rows.length ? (
        <RowsTable label="Assumptions" rows={rows} rowKey={(a) => a.assumption_id} limit={25}
          rowProps={(a) => ({ 'data-assumption': a.assumption_id })}
          columns={[
            { head: 'ID', cell: (a) => <code className="text-[11.5px]">{a.assumption_id}</code>, className: 'whitespace-nowrap' },
            { head: 'Area', cell: (a) => a.area },
            { head: 'Statement', cell: (a) => <span className="block min-w-[260px] whitespace-normal">{a.statement}</span> },
            { head: 'Source', cell: (a) => a.source },
            { head: 'Status', cell: (a) => <Badge variant={statusVariant(a.approval_status)}>{a.approval_status}</Badge> },
            { head: 'Module', cell: (a) => <code className="text-[11.5px]">{a.module}</code> },
            { head: 'Recorded', cell: (a) => a.recorded_at ?? '-', className: 'whitespace-nowrap' },
          ]} />
      ) : (
        <Nothing>No assumption matches these filters.</Nothing>
      )}
      {reply.note && <p className={cn(NOTE, 'm-0')}>{reply.note}</p>}
    </Panel>
  )
}

export function AssumptionsTab({ filter }: { filter: AssumptionsFilter }) {
  const key = `assumptions|${filter.area}|${filter.status}|${filter.q}`
  const state = useReply(() => insightsApi.assumptions(filter.area, filter.status, filter.q), key,
    "The assumptions register can't be read right now.")
  const reply = state.value ?? state.last
  return (
    <>
      <Filters key={filter.q} filter={filter} reply={reply?.ready ? reply : null} />
      <InsightsState state={state} label="the assumptions" notReadyTitle="The assumptions register is not made yet">
        {(r) => <Register reply={r} filter={filter} />}
      </InsightsState>
    </>
  )
}
