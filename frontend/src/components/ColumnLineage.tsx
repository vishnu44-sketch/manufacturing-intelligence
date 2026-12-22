// 21-Dec: the end-to-end column lineage of one table (the Lineage section's "Columns" view on the Data Catalog page;
// catalogApi.columnLineage -> /api/catalog/column-lineage/<fqn>): Files -> Bronze -> Silver -> Gold -> Power BI, each
// item a card with its columns. A column a data quality rule failed on is red (tint + icon + its rule code), every other
// column blue; a column fed by a failed one carries a warning icon. Curved lines join a column to the column it feeds
// (red when the data comes from a failed column; dashed when the server matched the columns by name); an item link
// without column details joins the two card headers (dotted). An opened card with many columns scrolls; a line to a
// row out of sight goes to the card's header. The reply's notes are shown above the drawing.
// Plain HTML + SVG (no ECharts): the line ends are measured from the rows on screen (refs + ResizeObserver), the
// places and curves are pure helpers in columnLineageData.ts. Hover / focus a column: its whole path upstream and
// downstream lights up, the rest dims (a click on a blue column keeps it lit). A click on a card's name centres the
// lineage on it; a click on a red column (or a rule code) opens that rule's drawer.
import {
  Box as BoxIcon, ChartColumn, ChevronDown, ChevronUp, CircleX, FileSpreadsheet, Info, ShieldX, Table2, TriangleAlert, Workflow,
} from 'lucide-react'
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { catalogApi } from '../catalogApi'
import type { CatalogColumnLineage, ColumnLineageColumn, ColumnLineageNode, ColumnRuleRef } from '../catalogTypes'
import {
  type Box, type Wire, boxIn, colKey, curve, headKey, layerColumns, layerName, lineageCounts, linkedColumns, mainRule,
  outOfSight, pathOf, ruleLabel, shownColumns, wireLit, wiresOf,
} from './columnLineageData'
import { CAPTION, Empty, ErrorBox } from './maintenanceParts'

export interface ColumnLineageProps {
  start: string
  type: string
  onCentre: (fqn: string, type: string) => void
  onRule: (fqn: string, title: string) => void
}

const ICON: Record<string, typeof Table2> = { table: Table2, container: FileSpreadsheet, dashboard: ChartColumn, pipeline: Workflow }
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** Reads the column lineage of the start and shows it (or why it cannot). */
export default function ColumnLineage({ start, type, onCentre, onRule }: ColumnLineageProps) {
  const [reply, setReply] = useState<CatalogColumnLineage | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  useEffect(() => {
    if (!start) return
    let gone = false
    setReply(null)
    setError('')
    catalogApi.columnLineage(start, type)
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => {
        if (!gone && !(err instanceof AuthError)) setError(`Data unavailable - ${problemText(err, 'the column lineage could not be read.')}`)
      })
    return () => { gone = true }
  }, [start, type, tries])

  if (!start) return <Empty>Data unavailable - the catalog has no table to start the lineage from.</Empty>
  if (error) return <ErrorBox onRetry={() => setTries((n) => n + 1)}>{error}</ErrorBox>
  if (!reply) {
    return (
      <div data-column-lineage-loading="">
        <span className="sr-only" role="status">Loading the column lineage…</span>
        <div className="flex gap-6 overflow-hidden" aria-hidden="true">
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="flex w-[220px] flex-none flex-col gap-3">
              <Skeleton className="h-4 w-20 rounded" />
              <Skeleton className="h-48 w-full rounded-xl" />
            </div>
          ))}
        </div>
      </div>
    )
  }
  if (!reply.connected) {
    return <div data-column-lineage-state={reply.state}><Empty>Data unavailable - {reply.error || 'the data catalog is not connected.'}</Empty></div>
  }
  if (!reply.nodes.length) {
    return <div data-column-lineage-state="empty"><Empty>Data unavailable - the catalog has no column lineage for this table yet.</Empty></div>
  }
  return <ColumnLineageView key={`${reply.center}|${tries}`} lineage={reply} onCentre={onCentre} onRule={onRule} />
}

interface Drawn { width: number; height: number; d: Record<string, string> }

function same(a: Drawn, b: Drawn): boolean {
  if (a.width !== b.width || a.height !== b.height) return false
  const ka = Object.keys(a.d)
  return ka.length === Object.keys(b.d).length && ka.every((k) => a.d[k] === b.d[k])
}

/** The drawing itself (a connected reply with at least one item). */
export function ColumnLineageView({ lineage, onCentre, onRule }:
  { lineage: CatalogColumnLineage; onCentre: (fqn: string, type: string) => void; onRule: (fqn: string, title: string) => void }) {
  const columns = useMemo(() => layerColumns(lineage), [lineage])
  const linked = useMemo(() => linkedColumns(lineage), [lineage])
  const [open, setOpen] = useState<Set<string>>(() => new Set())
  const [hover, setHover] = useState<string | null>(null)
  const [pinned, setPinned] = useState<string | null>(null)
  const shown = useMemo(() => new Map(lineage.nodes.map((n) => [n.fqn, shownColumns(n, linked.get(n.fqn), open.has(n.fqn))])), [lineage, linked, open])
  const shownNames = useMemo(() => new Map([...shown].map(([f, cols]) => [f, new Set(cols.map((c) => c.name))])), [shown])
  const wires = useMemo(() => wiresOf(lineage, (f) => shownNames.get(f) ?? new Set()), [lineage, shownNames])
  const lit = hover ?? pinned
  const path = useMemo(() => (lit ? pathOf(lineage, lit) : null), [lineage, lit])
  const counts = useMemo(() => lineageCounts(lineage), [lineage])
  const center = lineage.nodes.find((n) => n.fqn === lineage.center)

  // the line ends, measured on screen relative to the drawing (zero sizes - e.g. in tests - still give a curve)
  const canvas = useRef<HTMLDivElement>(null)
  const spots = useRef(new Map<string, HTMLElement>())
  const wiresNow = useRef<Wire[]>(wires)
  wiresNow.current = wires
  const [drawn, setDrawn] = useState<Drawn>({ width: 0, height: 0, d: {} })
  const measure = useCallback(() => {
    const root = canvas.current
    if (!root) return
    const base = root.getBoundingClientRect()
    const d: Record<string, string> = {}
    // a row scrolled out of sight in its card: the line goes to the card's header
    const end = (key: string, node: string): Box | null => {
      const el = spots.current.get(key)
      if (!el) return null
      const box = boxIn(el.getBoundingClientRect(), base)
      const body = el.closest('[data-card-body]')
      if (key !== headKey(node) && body && outOfSight(box, boxIn(body.getBoundingClientRect(), base))) {
        const head = spots.current.get(headKey(node))
        return head ? boxIn(head.getBoundingClientRect(), base) : box
      }
      return box
    }
    for (const w of wiresNow.current) {
      const a = end(w.from, w.fromNode)
      const b = end(w.to, w.toNode)
      if (a && b) d[w.id] = curve(a, b)
    }
    const next = { width: root.scrollWidth, height: root.scrollHeight, d }
    setDrawn((now) => (same(now, next) ? now : next))
  }, [])
  useLayoutEffect(() => { measure() })
  useEffect(() => {
    const root = canvas.current
    window.addEventListener('resize', measure)
    let watch: ResizeObserver | null = null
    if (root && typeof ResizeObserver !== 'undefined') {
      watch = new ResizeObserver(() => measure())
      watch.observe(root)
    }
    return () => { window.removeEventListener('resize', measure); watch?.disconnect() }
  }, [measure])
  const spot = useCallback((key: string) => (el: HTMLElement | null) => {
    if (el) spots.current.set(key, el)
    else spots.current.delete(key)
  }, [])

  const marker = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  // dim lines first, then blue, then red, the lit path on top
  const order = (w: Wire) => (path ? (wireLit(w, path) ? 2 : 0) : 1) * 2 + (w.failed ? 1 : 0)
  const drawOrder = [...wires].sort((a, b) => order(a) - order(b))
  const toggleOpen = (fqn: string) => setOpen((now) => {
    const next = new Set(now)
    if (next.has(fqn)) next.delete(fqn)
    else next.add(fqn)
    return next
  })

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <p className="m-0 flex flex-wrap items-center gap-2 text-[13px]" data-column-lineage-summary="">
        {counts.failedColumns || counts.failedItems ? (
          <>
            <Badge variant="destructive"><CircleX aria-hidden="true" />{plural(counts.failedColumns, 'failed column')}</Badge>
            <span className="text-muted-foreground">
              in {plural(counts.failedItems, 'item')} on this path
              {counts.affected ? ` · ${plural(counts.affected, 'column')} further on get their data from a failed column` : ''}
            </span>
          </>
        ) : <span className="text-muted-foreground">No failed rule on this path - every column is shown in blue.</span>}
      </p>
      {(lineage.notes ?? []).length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Notes" data-column-lineage-notes="">
          {(lineage.notes ?? []).map((note) => (
            <li key={note} className="flex items-start gap-2 text-[12.5px] text-muted-foreground"><Info aria-hidden="true" className="mt-0.5 size-3.5 flex-none" />{note}</li>
          ))}
        </ul>
      )}
      <div className="relative min-w-0 overflow-x-auto rounded-xl border border-border bg-muted/50" onScrollCapture={measure}
        role="group" data-column-lineage=""
        aria-label={`End-to-end column lineage of ${center?.name ?? 'the table'}: ${plural(lineage.nodes.length, 'item')}, ${plural(lineage.column_edges.length, 'column link')}`}>
        <div ref={canvas} className="relative inline-flex min-w-full items-stretch gap-[84px] p-5">
          <svg aria-hidden="true" className="pointer-events-none absolute top-0 left-0 overflow-visible" width={drawn.width} height={drawn.height} data-lineage-lines="">
            <defs>
              {(['blue', 'red'] as const).map((tone) => (
                <marker key={tone} id={`${marker}-${tone}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                  <path d="M 0 1 L 9 5 L 0 9 z" className={tone === 'red' ? 'fill-destructive' : 'fill-primary'} />
                </marker>
              ))}
            </defs>
            {drawOrder.map((w) => {
              const d = drawn.d[w.id]
              if (!d) return null
              const on = path ? wireLit(w, path) : null
              return (
                <path key={w.id} d={d} data-wire={w.id} data-failed={w.failed ? 'true' : 'false'}
                  data-inferred={w.inferred ? 'true' : 'false'} data-item-link={w.pairs.length ? undefined : 'true'}
                  data-lit={on === null ? undefined : on ? 'on' : 'dim'}
                  className={cn('fill-none transition-opacity duration-150', w.failed ? 'stroke-destructive' : 'stroke-primary')}
                  strokeWidth={on ? 3 : 2} strokeLinecap="round" strokeLinejoin="round"
                  strokeDasharray={!w.pairs.length ? '0.5 6' : w.inferred ? '7 5' : undefined}
                  opacity={on === null ? 0.75 : on ? 1 : 0.12}
                  markerEnd={`url(#${marker}-${w.failed ? 'red' : 'blue'})`} />
              )
            })}
          </svg>
          {columns.map((col) => (
            <section key={col.place} aria-label={`${col.name} layer`} data-layer-column={col.name} className="relative z-[1] flex flex-none flex-col gap-3">
              <h3 className={cn(CAPTION, 'm-0 flex items-center gap-1.5')}>
                {col.name}<span className="font-normal tracking-normal normal-case">· {col.nodes.length}</span>
              </h3>
              <div className="flex flex-1 flex-col justify-center gap-6">
                {col.nodes.map((node) => (
                  <Card key={node.fqn} node={node} center={node.fqn === lineage.center} shown={shown.get(node.fqn) ?? node.columns}
                    foldable={shownColumns(node, linked.get(node.fqn), false).length < node.columns.length}
                    open={open.has(node.fqn)} onToggle={() => toggleOpen(node.fqn)} path={path} pinned={pinned}
                    spot={spot} onCentre={onCentre} onRule={onRule}
                    onHover={setHover} onPin={(key) => setPinned((now) => (now === key ? null : key))} />
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
      <Legend />
    </div>
  )
}

function Card({ node, center, shown, foldable, open, onToggle, path, pinned, spot, onCentre, onRule, onHover, onPin }: {
  node: ColumnLineageNode; center: boolean; shown: ColumnLineageColumn[]; foldable: boolean; open: boolean; onToggle: () => void
  path: Set<string> | null; pinned: string | null; spot: (key: string) => (el: HTMLElement | null) => void
  onCentre: (fqn: string, type: string) => void; onRule: (fqn: string, title: string) => void
  onHover: (key: string | null) => void; onPin: (key: string) => void
}) {
  const Icon = ICON[node.type] ?? BoxIcon
  const badRules = node.table_rules.filter((r) => r.status === 'failed')
  const headBad = badRules.length > 0
  const failedHere = node.failed || headBad || node.columns.some((c) => c.failed)
  const canCentre = node.centrable && !center
  const dimmed = path !== null && !node.columns.some((c) => path.has(colKey(node.fqn, c.name)))
  const title = (
    <>
      <Icon aria-hidden="true" className={cn('mt-0.5 size-4 flex-none', headBad ? 'text-destructive' : 'text-primary')} />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[13px] leading-snug font-semibold text-heading" title={node.name}>{node.name}</span>
        <span className="truncate text-[11px] text-muted-foreground" title={node.service}>{layerName(node.layer)}{node.service ? ` · ${node.service}` : ''}</span>
      </span>
    </>
  )
  return (
    <article data-lineage-card={node.name} data-layer={node.layer} data-failed={failedHere ? 'true' : 'false'} data-center={center ? 'true' : undefined}
      data-affected={node.affected && !failedHere ? 'true' : undefined}
      aria-label={`${node.name}, ${layerName(node.layer)}${center ? ', the centre' : ''}${failedHere ? ', has a failed rule' : node.affected ? ', gets data from a failed item' : ''}`}
      className={cn('w-[248px] flex-none overflow-hidden rounded-xl border bg-card shadow-sm transition-opacity duration-150',
        failedHere ? 'border-destructive/60' : 'border-border',
        center && 'shadow-md ring-2 ring-primary ring-offset-2 ring-offset-background',
        dimmed && 'opacity-45')}>
      <header ref={spot(headKey(node.fqn))} data-card-head=""
        className={cn('flex flex-col gap-1.5 border-b px-3 py-2', headBad ? 'border-destructive/30 bg-danger-soft' : 'border-border bg-muted',
          node.affected && !failedHere && 'border-l-4 border-l-destructive/50 pl-2')}
        title={node.affected && !failedHere ? 'Gets data from an item with a failed rule' : undefined}>
        <div className="flex items-start gap-2">
          {canCentre ? (
            <button type="button" onClick={() => onCentre(node.fqn, node.type || 'table')} aria-label={`Centre the lineage on ${node.name}`}
              title="Centre the lineage here"
              className="-m-1 flex min-w-0 flex-1 items-start gap-2 rounded-md p-1 text-left hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
              {title}
            </button>
          ) : <div className="flex min-w-0 flex-1 items-start gap-2">{title}</div>}
          {center && <Badge variant="default" className="mt-0.5">Centre</Badge>}
        </div>
        {node.table_rules.length > 0 && (
          <div className="flex flex-wrap gap-1" aria-label={`Rules on ${node.name}`} data-table-rules="">
            {node.table_rules.map((r) => <RuleChip key={r.fqn} rule={r} onRule={onRule} />)}
          </div>
        )}
      </header>
      {node.columns.length ? (
        <ul className={cn('m-0 flex list-none flex-col p-0 py-1', open && 'max-h-[340px] overflow-y-auto overscroll-contain')}
          aria-label={`Columns of ${node.name}`} data-card-body="">
          {shown.map((c) => (
            <Row key={c.name} node={node} column={c} path={path} pinned={pinned} spot={spot} onRule={onRule} onHover={onHover} onPin={onPin} />
          ))}
        </ul>
      ) : <p className="m-0 px-3 py-2 text-[12px] text-muted-foreground">No columns in the catalog</p>}
      {foldable && (
        <button type="button" onClick={onToggle} aria-expanded={open}
          className="flex w-full items-center justify-center gap-1 border-t border-border px-3 py-1.5 text-[12px] font-medium text-primary hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
          {open ? <><ChevronUp aria-hidden="true" className="size-3.5" />Show fewer columns</>
            : <><ChevronDown aria-hidden="true" className="size-3.5" />Show all {node.columns.length} columns</>}
        </button>
      )}
    </article>
  )
}

function RuleChip({ rule, onRule }: { rule: ColumnRuleRef; onRule: (fqn: string, title: string) => void }) {
  const failed = rule.status === 'failed'
  return (
    <button type="button" onClick={() => onRule(rule.fqn, rule.title)} data-rule-code={rule.code} data-rule-status={rule.status}
      aria-label={`Rule ${ruleLabel(rule)}: ${rule.title} - ${failed ? 'failed' : rule.status.replace('_', ' ')}. Open the rule`}
      title={rule.title}
      className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold focus-visible:outline-2 focus-visible:outline-ring',
        failed ? 'bg-destructive text-destructive-foreground hover:bg-destructive/90' : 'bg-secondary text-secondary-foreground hover:bg-accent')}>
      {failed && <ShieldX aria-hidden="true" className="size-3" />}{ruleLabel(rule)}
    </button>
  )
}

function Row({ node, column: c, path, pinned, spot, onRule, onHover, onPin }: {
  node: ColumnLineageNode; column: ColumnLineageColumn; path: Set<string> | null; pinned: string | null
  spot: (key: string) => (el: HTMLElement | null) => void; onRule: (fqn: string, title: string) => void
  onHover: (key: string | null) => void; onPin: (key: string) => void
}) {
  const key = colKey(node.fqn, c.name)
  const rule = c.failed ? mainRule(c.rules) : null
  const failedRules = c.rules.filter((r) => r.status === 'failed')
  const codes = (failedRules.length ? failedRules : c.rules).map(ruleLabel)
  const lit = path ? (path.has(key) ? 'on' : 'dim') : undefined
  const words = c.failed
    ? `${c.name}, ${c.data_type || 'column'}, failed rule ${codes.join(', ')}${rule ? ` ${rule.title}` : ''} - open the rule`
    : `${c.name}, ${c.data_type || 'column'}${c.affected ? ', gets data from a failed column' : ''} - show its path`
  return (
    <li ref={spot(key)} data-column={c.name} data-failed={c.failed ? 'true' : 'false'} data-affected={c.affected ? 'true' : 'false'} data-lit={lit}>
      <button type="button" aria-label={words} aria-pressed={c.failed ? undefined : pinned === key}
        title={c.failed && rule ? rule.title : c.affected ? 'Gets data from a failed column' : undefined}
        onMouseEnter={() => onHover(key)} onMouseLeave={() => onHover(null)} onFocus={() => onHover(key)} onBlur={() => onHover(null)}
        onClick={() => (c.failed && rule ? onRule(rule.fqn, rule.title) : onPin(key))}
        className={cn('flex w-full min-w-0 items-center gap-2 px-3 py-[5px] text-left text-[12.5px] transition-[background-color,opacity] duration-150',
          'focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring',
          c.failed ? 'bg-danger-soft text-destructive hover:bg-destructive/15' : 'text-primary hover:bg-primary-soft',
          lit === 'on' && !c.failed && 'bg-primary-soft',
          lit === 'on' && 'font-semibold',
          lit === 'dim' && 'opacity-35',
          pinned === key && 'ring-1 ring-primary ring-inset')}>
        {c.failed ? <CircleX aria-hidden="true" className="size-3.5 flex-none text-destructive" />
          : c.affected ? <TriangleAlert aria-hidden="true" className="size-3.5 flex-none text-destructive/80" />
          : <span aria-hidden="true" className="mx-[3px] size-2 flex-none rounded-full bg-primary" />}
        <span className="min-w-0 flex-1 truncate font-medium">{c.name}</span>
        {c.failed && codes.map((code) => (
          <span key={code} data-rule-badge={code} className="flex-none rounded bg-destructive px-1.5 py-px text-[10.5px] leading-tight font-semibold text-destructive-foreground">{code}</span>
        ))}
        <span className="max-w-[80px] flex-none truncate font-mono text-[11px] font-normal text-muted-foreground" title={c.data_type}>{c.data_type}</span>
      </button>
    </li>
  )
}

function Legend() {
  const item = 'flex items-center gap-1.5'
  return (
    <ul aria-label="Legend" className="m-0 flex list-none flex-wrap items-center gap-x-5 gap-y-1.5 p-0 text-[12px] text-muted-foreground" data-column-lineage-legend="">
      <li className={item}>
        <span className="inline-flex items-center gap-1 rounded bg-danger-soft px-1.5 py-px font-medium text-destructive"><CircleX aria-hidden="true" className="size-3" />Column</span>
        Failed rule (red, with its rule code)
      </li>
      <li className={item}>
        <span className="inline-flex items-center gap-1 rounded bg-primary-soft px-1.5 py-px font-medium text-primary"><span aria-hidden="true" className="size-1.5 rounded-full bg-primary" />Column</span>
        Column (blue)
      </li>
      <li className={item}><TriangleAlert aria-hidden="true" className="size-3.5 text-destructive/80" />Gets data from a failed column</li>
      <li className={item}><svg aria-hidden="true" width="28" height="8"><path d="M2 4 H26" className="stroke-destructive" strokeWidth="2" strokeLinecap="round" /></svg>Data from a failed column</li>
      <li className={item}><svg aria-hidden="true" width="28" height="8"><path d="M2 4 H26" className="stroke-primary" strokeWidth="2" strokeLinecap="round" /></svg>Data flow</li>
      <li className={item}><svg aria-hidden="true" width="28" height="8"><path d="M2 4 H26" className="stroke-primary" strokeWidth="2" strokeLinecap="round" strokeDasharray="7 5" /></svg>Dashed = matched by column name</li>
      <li className={item}><svg aria-hidden="true" width="28" height="8"><path d="M2 4 H26" className="stroke-primary" strokeWidth="2" strokeLinecap="round" strokeDasharray="0.5 6" /></svg>Dotted = item link (no column details)</li>
    </ul>
  )
}
