// 21-Dec: the Data Catalog page (/catalog, every signed-in user) - what the office OpenMetadata server holds, read-only
// (catalogApi.ts -> portal/catalog_om.py; no AI call on the page itself):
// - KPI tiles: the tables (by layer), the rules passed and failed, the last pipeline run; the services under them.
// - Data quality: every rule with its status (icon + word), table / column, last run and message; All / Failed /
//   Passed; a click opens the rule's drawer (its history and the failed records).
// - Tables: a search box (names, descriptions, column names) and Bronze / Silver / Gold; a click opens the table's
//   drawer (columns, description, dbt SQL, its rules, "Show its lineage").
// - Lineage: the flow chart Files -> Bronze -> Silver -> Gold -> Power BI around one table (a silver table at first;
//   the picker or a click on a card centres it on another one), with the column links of the centre. "Tables | Columns":
//   Columns = the end-to-end column lineage (ColumnLineage.tsx; failed rule columns red, the others blue) - opened
//   from a rule's "Show end-to-end lineage" and a table's "Show its lineage".
// Not connected / cannot be reached / token refused: one clear card, no empty sections. The page robot (PageHelpWidget)
// gets the table open in a drawer and the lineage start; its answers come from the catalog on the server.
import {
  ArrowRight, Columns3, Database, Info, LayoutDashboard, MessagesSquare, Network, Search, Settings2, ShieldCheck, ShieldX, Workflow,
} from 'lucide-react'
import { type ReactNode, Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { catalogApi } from '../catalogApi'
import type {
  CatalogConnectionState, CatalogLineage, CatalogOverview, CatalogQuality, CatalogRule, CatalogTables, RuleFilter,
} from '../catalogTypes'
import { usePageHelpContext, usePageHelpDock } from '../pageHelp'
import { useRouter } from '../router'
import CatalogChats from './CatalogChats'
import CatalogConnectionForm from './CatalogConnection'
import ColumnLineage from './ColumnLineage'
import { RuleDrawer, StatusBadge, TableDrawer } from './CatalogDrawer'
import {
  FLOW, LAYER_TEXT, STATE_TITLE, catalogHelpContext, columnLinks, defaultLineageStart, flowLayout, runText, whenText,
} from './catalogData'
import { CAPTION, Empty, ErrorBox, NOTE, Panel, TILE, count } from './maintenanceParts'

const LineageChart = lazy(() => import('../charts/LineageChart'))

const SEARCH_WAIT = 250
const ROW = 'flex w-full min-w-0 items-start gap-3 rounded-lg border border-border bg-card px-3 py-2.5 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'
type LayerFilter = 'all' | 'bronze' | 'silver' | 'gold'
type LineageView = 'tables' | 'columns'

function Tile({ caption, value, sub, icon, tone }: { caption: string; value: ReactNode; sub?: ReactNode; icon: ReactNode; tone?: 'good' | 'bad' }) {
  return (
    <div className={TILE} data-kpi={caption}>
      <span className={cn(CAPTION, 'flex items-center gap-1.5')}>{icon}{caption}</span>
      <span className={cn('text-[22px] leading-tight font-semibold text-heading', tone === 'good' && 'text-success', tone === 'bad' && 'text-destructive')}
        data-kpi-value="">{value}</span>
      {sub && <span className="text-[12px] leading-snug text-muted-foreground">{sub}</span>}
    </div>
  )
}

function StateCard({ overview, connection, onSaved }:
  { overview: CatalogOverview; connection: CatalogConnectionState | null; onSaved: () => void }) {
  return (
    <Card className="flex flex-col gap-2 px-5 py-5" data-catalog-state={overview.state}>
      <h2 className="m-0 flex items-center gap-2 text-[16px] font-semibold text-heading">
        <Info aria-hidden="true" className="size-5 text-primary" />{STATE_TITLE[overview.state] ?? STATE_TITLE.error}
      </h2>
      <p className={cn(NOTE, 'm-0')}>
        This page shows the tables, data quality rules and lineage of the company&apos;s data catalog once an admin connects
        it with its address and a read-only access token.
      </p>
      {connection?.problem && <p className="m-0 text-[13px] text-destructive">{connection.problem}</p>}
      {connection?.can_edit ? (
        <div className="mt-2 border-t border-border pt-4"><CatalogConnectionForm state={connection} onSaved={onSaved} /></div>
      ) : connection && <p className={cn(NOTE, 'm-0')}>Ask an administrator to connect the catalog.</p>}
    </Card>
  )
}

function Kpis({ overview }: { overview: CatalogOverview }) {
  const t = overview.tables
  const r = overview.rules
  const run = overview.last_run
  return (
    <section aria-label="Catalog in numbers" className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-3">
      <Tile caption="Tables" icon={<Database aria-hidden="true" className="size-3.5" />} value={count(t?.total)}
        sub={t ? `Bronze ${t.bronze} · Silver ${t.silver} · Gold ${t.gold}${t.other ? ` · Other ${t.other}` : ''}` : 'Data unavailable'} />
      <Tile caption="Rules passed" icon={<ShieldCheck aria-hidden="true" className="size-3.5" />} value={count(r?.passed)} tone="good"
        sub={r ? `of ${count(r.total)} data quality rules` : 'Data unavailable'} />
      <Tile caption="Rules failed" icon={<ShieldX aria-hidden="true" className="size-3.5" />} value={count(r?.failed)} tone={r?.failed ? 'bad' : undefined}
        sub={r ? (r.other ? `${count(r.other)} not run or stopped` : 'every rule has a result') : 'Data unavailable'} />
      <Tile caption="Last pipeline run" icon={<Workflow aria-hidden="true" className="size-3.5" />}
        value={<span className="text-[18px]">{run ? runText(run.status) : 'No run yet'}</span>}
        sub={run ? `${run.pipeline} · ${whenText(run.at)}` : 'Data unavailable - the catalog has no pipeline run'} />
    </section>
  )
}

function Services({ overview }: { overview: CatalogOverview }) {
  if (!overview.services.length) return null
  const what = { database: 'tables', pipeline: 'pipelines', storage: 'files', dashboard: 'report pages' } as const
  return (
    <ul aria-label="Services" className="m-0 flex list-none flex-wrap gap-2 p-0">
      {overview.services.map((s) => (
        <li key={`${s.kind}:${s.name}`} className="rounded-full border border-border bg-card px-3 py-1 text-[12.5px]" data-service={s.name}>
          <span className="font-medium text-heading">{s.name}</span>
          <span className="text-muted-foreground"> · {s.service_type || s.kind}{s.assets != null ? ` · ${count(s.assets)} ${what[s.kind]}` : ''}</span>
        </li>
      ))}
    </ul>
  )
}

/** One read with its loading / error state: [reply, error, retry]. */
function useCatalog<T>(read: (() => Promise<T>) | null, key: string): [T | null, string, () => void] {
  const [reply, setReply] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (!read) return
    let gone = false
    setError('')
    read()
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'The catalog could not be read - please try again.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- read is made from key
  }, [key, tries, read === null])
  return [reply, error, () => setTries((n) => n + 1)]
}

function Quality({ onOpen }: { onOpen: (rule: CatalogRule) => void }) {
  const [filter, setFilter] = useState<RuleFilter>('all')
  const [reply, error, retry] = useCatalog<CatalogQuality>(() => catalogApi.quality(filter), filter)
  const counts = reply?.counts
  const label = (f: RuleFilter, name: string) => `${name}${counts ? ` (${f === 'all' ? counts.total : f === 'failed' ? counts.failed : counts.passed})` : ''}`
  return (
    <Panel title="Data quality" label="Data quality rules" note="Each rule checks a table or a column; a click shows its history and the failed records."
      action={(
        <Segmented aria-label="Show the rules">
          {(['all', 'failed', 'passed'] as RuleFilter[]).map((f) => (
            <SegmentedItem key={f} pressed={filter === f} onClick={() => setFilter(f)}>{label(f, f === 'all' ? 'All' : f === 'failed' ? 'Failed' : 'Passed')}</SegmentedItem>
          ))}
        </Segmented>
      )}>
      {error ? <ErrorBox onRetry={retry}>{error}</ErrorBox>
        : !reply ? <Skeleton className="h-40 w-full rounded-lg" />
        : !reply.rules.length ? <Empty>{filter === 'failed' ? 'No rule failed on its last run.' : filter === 'passed' ? 'No rule passed on its last run.' : 'Data unavailable - the catalog has no data quality rules.'}</Empty>
        : (
          <ul className="m-0 flex max-h-[520px] list-none flex-col gap-2 overflow-y-auto p-0" data-rule-list="">
            {reply.rules.map((rule) => (
              <li key={rule.fqn}>
                <button type="button" className={ROW} onClick={() => onOpen(rule)} data-rule={rule.name}>
                  <StatusBadge status={rule.status} />
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span className="truncate text-[13.5px] font-semibold text-heading">{rule.title}</span>
                    <span className="truncate text-[12px] text-muted-foreground">
                      {rule.table_name}{rule.column ? ` · ${rule.column}` : ''}{rule.last_run ? ` · ${whenText(rule.last_run)}` : ''}
                    </span>
                    {rule.status === 'failed' && rule.message && <span className="line-clamp-2 text-[12.5px] text-destructive">{rule.message}</span>}
                  </span>
                  <ArrowRight aria-hidden="true" className="mt-1 size-4 flex-none text-muted-foreground" />
                </button>
              </li>
            ))}
          </ul>
        )}
    </Panel>
  )
}

function Tables({ onOpen }: { onOpen: (fqn: string, name: string) => void }) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [layer, setLayer] = useState<LayerFilter>('all')
  useEffect(() => {
    const wait = window.setTimeout(() => setQ(text.trim()), SEARCH_WAIT)
    return () => window.clearTimeout(wait)
  }, [text])
  const [reply, error, retry] = useCatalog<CatalogTables>(() => catalogApi.tables({ q, layer }), `${q}|${layer}`)
  return (
    <Panel title="Tables" note="Search names, descriptions and column names; a click shows the columns, the description and the SQL."
      action={(
        <Segmented aria-label="Layer">
          {(['all', 'bronze', 'silver', 'gold'] as LayerFilter[]).map((l) => (
            <SegmentedItem key={l} pressed={layer === l} onClick={() => setLayer(l)}>{l === 'all' ? 'All' : LAYER_TEXT[l]}</SegmentedItem>
          ))}
        </Segmented>
      )}>
      <label className="relative block">
        <span className="sr-only">Search the tables</span>
        <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Search tables and columns..." className="pl-9" maxLength={100} />
      </label>
      {error ? <ErrorBox onRetry={retry}>{error}</ErrorBox>
        : !reply ? <Skeleton className="h-40 w-full rounded-lg" />
        : !reply.tables.length ? <Empty>{q || layer !== 'all' ? 'No table matches this search.' : 'Data unavailable - the catalog has no tables.'}</Empty>
        : (
          <ul className="m-0 grid max-h-[520px] list-none grid-cols-[repeat(auto-fill,minmax(260px,1fr))] gap-2 overflow-y-auto p-0" data-table-list="">
            {reply.tables.map((t) => (
              <li key={t.fqn} className="min-w-0">
                <button type="button" className={cn(ROW, 'h-full flex-col gap-1')} onClick={() => onOpen(t.fqn, t.name)} data-table={t.name}>
                  <span className="flex w-full min-w-0 items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-[13.5px] font-semibold text-heading">{t.name}</span>
                    <Badge variant="outline" data-layer={t.layer}>{LAYER_TEXT[t.layer]}</Badge>
                  </span>
                  <span className="line-clamp-2 text-[12.5px] text-muted-foreground">{t.description || 'No description'}</span>
                  <span className="text-[12px] text-muted-foreground">
                    {count(t.columns)} columns
                    {t.rules.failed ? <span className="text-destructive"> · {t.rules.failed} rule{t.rules.failed === 1 ? '' : 's'} failed</span>
                      : t.rules.passed ? ` · ${t.rules.passed} rule${t.rules.passed === 1 ? '' : 's'} passed` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
    </Panel>
  )
}

function Lineage({ start, type, choices, view, onView, onStart, onOpenTable, onRule }:
  { start: string; type: string; choices: { fqn: string; name: string }[]; view: LineageView; onView: (view: LineageView) => void
    onStart: (fqn: string, type: string) => void; onOpenTable: (fqn: string, name: string) => void
    onRule: (fqn: string, title: string) => void }) {
  const columns = view === 'columns'
  const [reply, error, retry] = useCatalog<CatalogLineage>(start && !columns ? () => catalogApi.lineage(start, type) : null, `${start}|${type}`)
  const lineage = reply?.connected ? reply : null
  const layout = useMemo(() => (lineage ? flowLayout(lineage) : null), [lineage])
  const [selected, setSelected] = useState<string | null>(null)
  useEffect(() => { setSelected(null) }, [start])
  const center = lineage?.nodes.find((n) => n.fqn === lineage.center)
  const links = lineage && lineage.center ? columnLinks(lineage, lineage.center) : []
  const picked = lineage?.nodes.find((n) => n.fqn === selected)

  function pick(fqn: string) {
    const node = lineage?.nodes.find((n) => n.fqn === fqn)
    if (!node) return
    if (node.centrable && fqn !== lineage?.center) onStart(fqn, node.type || 'table')
    else setSelected(fqn)
  }

  return (
    <Panel title="Lineage"
      note={columns
        ? `Every column from end to end: ${FLOW.map((f) => f.name).join(' → ')}. Red columns failed a data quality rule, the others are blue. Hover a column to follow its path; click a card's name to centre on it, a red column to open its rule.`
        : `How the data flows: ${FLOW.map((f) => f.name).join(' → ')}. Click a card to centre the lineage on it.`}
      action={(
        <div className="flex flex-wrap items-center gap-3">
          <Segmented aria-label="Lineage view">
            <SegmentedItem pressed={!columns} onClick={() => onView('tables')}><Network aria-hidden="true" />Tables</SegmentedItem>
            <SegmentedItem pressed={columns} onClick={() => onView('columns')}><Columns3 aria-hidden="true" />Columns</SegmentedItem>
          </Segmented>
          {choices.length > 0 && (
            <label className="flex items-center gap-2 text-[12.5px] text-muted-foreground">
              <span>Start at</span>
              <select className="h-8 max-w-[240px] rounded-md border border-border bg-card px-2 text-[12.5px] text-heading"
                value={choices.some((c) => c.fqn === start) ? start : ''} onChange={(e) => onStart(e.target.value, 'table')}>
                {!choices.some((c) => c.fqn === start) && <option value="">{center?.name ?? 'Choose a table'}</option>}
                {choices.map((c) => <option key={c.fqn} value={c.fqn}>{c.name}</option>)}
              </select>
            </label>
          )}
        </div>
      )}>
      {columns ? <ColumnLineage start={start} type={type} onCentre={onStart} onRule={onRule} />
        : !start ? <Empty>Data unavailable - the catalog has no table to start the lineage from.</Empty>
        : error ? <ErrorBox onRetry={retry}>{error}</ErrorBox>
        : !reply ? <Skeleton className="h-64 w-full rounded-lg" />
        : !lineage || !layout ? <Empty>{reply.error || 'Data unavailable - the lineage could not be read.'}</Empty>
        : lineage.nodes.length <= 1 ? <Empty>The catalog has no lineage for {center?.name ?? 'this table'} yet.</Empty>
        : (
          <>
            <Suspense fallback={<Skeleton className="h-64 w-full rounded-lg" />}>
              <LineageChart layout={layout} selected={selected} onSelect={pick}
                label={`Lineage of ${center?.name ?? ''}: ${lineage.nodes.length} items, ${lineage.edges.length} links`} />
            </Suspense>
            <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
              <div className="flex min-w-0 flex-1 flex-col gap-1.5" data-lineage-center="">
                <span className={CAPTION}>Centre</span>
                <span className="flex flex-wrap items-center gap-2 text-[13.5px] font-semibold text-heading">
                  {center?.name}
                  {center?.type === 'table' && (
                    <button type="button" className="text-[12.5px] font-medium text-primary hover:underline" onClick={() => onOpenTable(center.fqn, center.name)}>
                      Columns and SQL
                    </button>
                  )}
                </span>
                {links.length ? (
                  <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-[12.5px] text-muted-foreground" aria-label="Column links" data-column-links="">
                    {links.slice(0, 12).map((l, i) => <li key={i} className="[overflow-wrap:anywhere]">{l.text}</li>)}
                    {links.length > 12 && <li>+{links.length - 12} more column links</li>}
                  </ul>
                ) : <span className="text-[12.5px] text-muted-foreground">The catalog has no column links for it.</span>}
              </div>
              {picked && (
                <div className="flex min-w-0 flex-1 flex-col gap-1" data-lineage-picked="">
                  <span className={CAPTION}>Picked</span>
                  <span className="text-[13.5px] font-semibold text-heading [overflow-wrap:anywhere]">{picked.title}</span>
                  <span className="text-[12.5px] text-muted-foreground [overflow-wrap:anywhere]">{picked.type} · {picked.fqn}</span>
                </div>
              )}
            </div>
          </>
        )}
    </Panel>
  )
}

export default function CatalogPage({ view }: { view?: 'chat' } = {}) {
  const { navigate } = useRouter()
  const chat = view === 'chat'
  const chatArea = useRef<HTMLDivElement>(null)
  const [overview, setOverview] = useState<CatalogOverview | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [rule, setRule] = useState<{ fqn: string; title: string } | null>(null)
  const [table, setTable] = useState<{ fqn: string; name: string } | null>(null)
  const [start, setStart] = useState({ fqn: '', type: 'table' }) // the lineage's centre
  const [lineageView, setLineageView] = useState<LineageView>('tables') // the flow of tables, or every column end to end
  const [choices, setChoices] = useState<{ fqn: string; name: string }[]>([])
  const [connection, setConnection] = useState<CatalogConnectionState | null>(null)
  const [editing, setEditing] = useState(false) // the connection form above a connected page (admins)

  useEffect(() => {
    let gone = false
    catalogApi.connection()
      .then((reply) => { if (!gone) setConnection(reply) })
      .catch(() => undefined) // without it the page still works; only the connection form is not offered
    return () => { gone = true }
  }, [tries])

  function connectionSaved() {
    setEditing(false)
    setOverview(null)
    setTries((n) => n + 1)
  }

  useEffect(() => {
    let gone = false
    setError('')
    catalogApi.overview()
      .then((reply) => { if (!gone) setOverview(reply) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The data catalog can't be read right now.")) })
    return () => { gone = true }
  }, [tries])

  // the lineage's table picker and its first start (a clean silver table)
  const connected = Boolean(overview?.connected)
  useEffect(() => {
    if (!connected) return
    let gone = false
    catalogApi.tables()
      .then((reply) => {
        if (gone || !reply.connected) return
        setChoices(reply.tables.map((t) => ({ fqn: t.fqn, name: t.name })))
        setStart((now) => (now.fqn ? now : { fqn: defaultLineageStart(reply.tables), type: 'table' }))
      })
      .catch(() => undefined) // the Tables section shows the error
    return () => { gone = true }
  }, [connected])

  const helpContext = catalogHelpContext(overview, { table: table?.fqn, lineage: start.fqn })
  usePageHelpContext('catalog', helpContext)
  // 21-Dec: the Chat tab - the page assistant drawn full size in the page (same conversation and AI chips as the robot)
  const chatReady = chat && Boolean(overview?.connected)
  usePageHelpDock(chatArea, chatReady)

  // a table's "Show its lineage" and a rule's "Show end-to-end lineage": the column lineage of that table
  function showLineage(fqn: string) {
    setRule(null)
    setTable(null)
    setStart({ fqn, type: 'table' })
    setLineageView('columns')
    window.setTimeout(() => document.querySelector('[aria-label="Lineage"]')?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }), 0)
  }

  return (
    <section aria-label="Data catalog" className="ui-scope @container flex min-w-0 flex-col gap-4" data-catalog="">
      <Segmented aria-label="Data catalog view" className="self-start">
        <SegmentedItem pressed={!chat} onClick={() => navigate('/catalog')}>
          <LayoutDashboard aria-hidden="true" className="size-4" />Overview
        </SegmentedItem>
        <SegmentedItem pressed={chat} onClick={() => navigate('/catalog?view=chat')}>
          <MessagesSquare aria-hidden="true" className="size-4" />Chat
        </SegmentedItem>
      </Segmented>
      {connection?.can_edit && (overview?.connected || error) && (
        editing ? (
          <Card className="px-5 py-5">
            <CatalogConnectionForm state={connection} onSaved={connectionSaved} onCancel={() => setEditing(false)} />
          </Card>
        ) : (
          <div className="flex justify-end">
            <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
              <Settings2 aria-hidden="true" />Catalog connection
            </Button>
          </div>
        )
      )}
      {error ? <ErrorBox onRetry={() => setTries((n) => n + 1)}>{error}</ErrorBox>
        : !overview ? (
          <>
            <span className="sr-only" role="status">Loading…</span>
            <div className="flex flex-col gap-4" aria-hidden="true">
              <Skeleton className="h-28 w-full rounded-xl" />
              <Skeleton className="h-56 w-full rounded-xl" />
            </div>
          </>
        ) : !overview.connected ? <StateCard overview={overview} connection={connection} onSaved={connectionSaved} />
        : chat ? (
          <div className="grid h-[calc(100vh-13rem)] min-h-[420px] grid-cols-1 gap-4 @[900px]:grid-cols-[260px_minmax(0,1fr)]">
            {/* the key of the assistant's greeting (page + selection): an opened chat is not greeted again */}
            <CatalogChats startedKey={`catalog||${JSON.stringify(helpContext.selection ?? {})}`} />
            <div ref={chatArea} className="min-h-0" data-catalog-chat="" />
          </div>
        ) : (
          <>
            <Kpis overview={overview} />
            <Services overview={overview} />
            {overview.notes.map((note) => (
              <p key={note} className="m-0 flex items-start gap-2 text-[13px] text-muted-foreground"><Info aria-hidden="true" className="mt-0.5 size-4 flex-none" />{note}</p>
            ))}
            <div className="grid min-w-0 grid-cols-1 gap-4 @[1100px]:grid-cols-2">
              <Quality onOpen={(r) => setRule({ fqn: r.fqn, title: r.title })} />
              <Tables onOpen={(fqn, name) => setTable({ fqn, name })} />
            </div>
            <Lineage start={start.fqn} type={start.type} choices={choices} view={lineageView} onView={setLineageView}
              onStart={(fqn, type) => setStart({ fqn, type })} onOpenTable={(fqn, name) => setTable({ fqn, name })}
              onRule={(fqn, title) => setRule({ fqn, title })} />
          </>
        )}
      {rule && <RuleDrawer key={rule.fqn} fqn={rule.fqn} title={rule.title} onClose={() => setRule(null)} onLineage={chat ? undefined : showLineage} />}
      {table && !rule && (
        <TableDrawer key={table.fqn} fqn={table.fqn} name={table.name} onClose={() => setTable(null)} onLineage={showLineage}
          onRule={(fqn, title) => setRule({ fqn, title })} />
      )}
    </section>
  )
}
