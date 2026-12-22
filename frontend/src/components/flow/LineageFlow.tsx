// 22-Dec owner: the shared lineage diagram (React Flow) - used by the Data Catalog lineage (CatalogLineageFlow.tsx)
// and later the product trace. Left to right in fixed stage columns; each item a small card (type icon, name, one key
// fact); curved lines with an arrow; big stages fold into one "152 items" card that opens on click (never more than
// about 60 cards). Colour: one calm colour per type (legend); red = failed, amber = warning / affected, neutral = normal;
// the start item is highlighted. Hover = the full path through the item, the rest dimmed; click = the card's rows
// (e.g. columns, with their links) open / close (22-Dec owner: no side panel); double-click = re-centre; Backward / Forward / Both; zoom, pan,
// fit to screen. Compact in the chat (sideways), full size on its own page. The pure parts: flowModel.ts.
// 22-Dec owner (2): a row that failed a rule is followed downstream through every card - those rows and lines are red
// and flow gently; each card can be dragged on its own (kept while the diagram stays, "Reset layout" puts it back);
// hovering a row lights its whole lineage (upstream and downstream) across the cards, the rest dimmed.
import '@xyflow/react/dist/style.css'
import './lineageFlow.css'
import {
  BaseEdge, Controls, type Edge, type EdgeProps, Handle, MarkerType, type Node, type NodeChangeset, type NodeProps,
  Position, ReactFlow, ReactFlowProvider, getBezierPath, useReactFlow,
} from '@xyflow/react'
import { ChevronDown, ChevronRight, Columns3, Info, Layers, type LucideIcon, Maximize, Plus, RotateCcw } from 'lucide-react'
import { type ReactNode, memo, useCallback, useEffect, useMemo, useState } from 'react'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { cn } from '@/lib/utils'
import {
  CARD_H, CARD_W, type FlowDirection, type FlowGraph, type FlowItem, type FlowLink, type FlowPort, PORT_H, PORTS_SHOWN,
  byDirection, cardHeight, columnPath, failedPath, groupItems, layout, pathThrough, portIndex, portsByItem, shownPairs,
  shownPorts,
} from './flowModel'

export interface FlowType { label: string; icon: LucideIcon; colour: string } // colour: a CSS variable, e.g. --blue

export interface LineageFlowProps {
  graph: FlowGraph
  types: Record<string, FlowType>
  compact?: boolean
  height?: number
  statusText?: { failed: string; warning: string }
  lineLegend?: { dashed: boolean; label: string }[]
  redText?: string // the legend of the red rows / lines that carry a failed row
  moreText?: string
  notes?: string[]
  toolbar?: ReactNode // e.g. "Open full size"
  busy?: string | null // the item whose next steps are loading
  onBadge?: (item: FlowItem, port: FlowPort, badge: string) => void // a row's badge (e.g. a failed rule's code) clicked
  onCount?: (item: FlowItem) => void // the card's count chip (e.g. "1 failed rule") clicked
  foldLegend?: boolean // 22-Dec owner: the legend behind a "Legend" button (the full-screen page)
  onRecentre?: (item: FlowItem) => void
  onMore?: (item: FlowItem, way: 'before' | 'after') => void
}

const GROUP: FlowType = { label: 'Group', icon: Layers, colour: '--muted' }
const STATUS_VAR = { failed: '--danger', warning: '--amber', normal: '--line-strong' } as const
const STATUS_LINE = { failed: '--danger', warning: '--amber', normal: '--faint' } as const
const FALLBACK: Record<string, string> = {
  '--danger': '#C00000', '--amber': '#946200', '--faint': '#8B95A1', '--line-strong': '#D3D8DF', '--brand': '#0B5FB3',
}
const AUTO_OPEN_MOST = 8 // the full-size diagram opens the cards with red rows when there are at most this many

/** A colour variable's value now (SVG markers need a real colour; it follows the light / dark theme). */
function cssColour(name: string): string {
  if (typeof window === 'undefined') return FALLBACK[name] ?? '#888'
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || FALLBACK[name] || '#888'
}

const NO_PORTS: Set<string> = new Set()

interface CardData extends Record<string, unknown> {
  item: FlowItem
  type: FlowType
  start: boolean
  open: boolean
  ports: FlowPort[]
  red: Set<string> // this card's rows that carry a failed row
  hot: Set<string> | null // this card's rows on the hovered row's path (null = no row hovered)
  dim: boolean
  order: number
  busy: boolean
  moreText: string
  allPorts: boolean // every row shown ("+ N more columns" clicked)
  onAllPorts: (item: string) => void
  onBadge?: (item: FlowItem, port: FlowPort, badge: string) => void
  onCount?: (item: FlowItem) => void
  onMore?: (item: FlowItem, way: 'before' | 'after') => void
  onPortHover: (item: string | null, port: string | null) => void
}

const Card = memo(function Card({ data }: NodeProps<Node<CardData, 'card'>>) {
  const { item, type, start, open, ports, red, hot, dim, order, busy, moreText, allPorts, onAllPorts, onBadge, onCount, onMore, onPortHover } = data
  const Icon = type.icon
  const status = item.status
  const redNames = (item.ports ?? []).filter((p) => red.has(p.id)).map((p) => p.label)
  const more = (way: 'before' | 'after') => (
    <button type="button" disabled={busy}
      className={cn('nodrag nopan absolute top-1/2 z-10 inline-flex -translate-y-1/2 items-center gap-0.5 rounded-full border bg-card px-1.5 py-0.5 text-[10.5px] font-semibold text-primary shadow-sm hover:bg-accent',
        way === 'before' ? '-left-3 -translate-x-full' : '-right-3 translate-x-full')}
      aria-label={`${moreText} ${way === 'before' ? 'before' : 'after'} ${item.label}`} data-flow-more={way}
      onClick={(e) => { e.stopPropagation(); onMore?.(item, way) }}
      onDoubleClick={(e) => e.stopPropagation()}>
      <Plus aria-hidden="true" className="size-3" />{busy ? '…' : 'more'}
    </button>
  )
  return (
    <div className={cn('lineage-card relative rounded-xl border bg-card text-left shadow-sm transition-opacity', dim && 'opacity-30',
      start && 'ring-2 ring-primary ring-offset-2 ring-offset-background')}
      style={{ width: CARD_W, borderColor: `var(${STATUS_VAR[status]})`, borderLeftWidth: status === 'normal' ? 1 : 4, animationDelay: `${order * 110}ms` }}
      data-flow-card={item.id} data-flow-status={status} data-flow-type={item.type} data-flow-start={start ? 'true' : undefined}
      data-flow-dim={dim ? 'true' : undefined} data-flow-open={open ? 'true' : undefined}
      data-flow-red={redNames.length ? 'true' : undefined}
      aria-label={`${item.label}${item.fact ? `, ${item.fact}` : ''}${item.count ? `, ${item.count.text}` : ''}${item.statusText ? `, ${item.statusText}` : ''}`}>
      <Handle type="target" position={Position.Left} id="in" isConnectable={false} style={{ top: CARD_H / 2 }} />
      <Handle type="source" position={Position.Right} id="out" isConnectable={false} style={{ top: CARD_H / 2 }} />
      {item.more?.before && more('before')}
      {item.more?.after && more('after')}
      <div className="flex gap-2.5 px-3 py-2.5" style={{ minHeight: CARD_H }}>
        <span className="mt-0.5 inline-flex size-7 shrink-0 items-center justify-center rounded-lg"
          style={{ color: `var(${type.colour})`, background: `color-mix(in srgb, var(${type.colour}) 14%, transparent)` }}>
          <Icon aria-hidden="true" className="size-4" />
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex items-center gap-1">
            <span className="truncate text-[13px] font-semibold text-heading" title={item.label}>{item.label}</span>
            {start && <span className="shrink-0 rounded bg-primary px-1 text-[9.5px] font-semibold tracking-wide text-primary-foreground uppercase">Start</span>}
          </span>
          {item.fact && <span className="truncate text-[11.5px] text-muted-foreground" title={item.fact}>{item.fact}</span>}
          <span className="flex min-w-0 items-center gap-1 overflow-hidden">
            {item.count && item.count.n > 0 && (
              onCount ? (
                <button type="button" className="nodrag nopan shrink-0 rounded px-1 text-[11px] font-semibold hover:underline"
                  style={{ color: 'var(--danger)', background: 'var(--danger-bg)' }} data-flow-count={item.count.n}
                  title="Show the failed records" onClick={(e) => { e.stopPropagation(); onCount(item) }}
                  onDoubleClick={(e) => e.stopPropagation()}>{item.count.text}</button>
              ) : (
                <span className="shrink-0 rounded px-1 text-[11px] font-semibold" style={{ color: 'var(--danger)', background: 'var(--danger-bg)' }}
                  data-flow-count={item.count.n}>{item.count.text}</span>
              )
            )}
            {item.statusText && (
              <span className="shrink-0 rounded px-1 text-[11px] font-semibold"
                style={{ color: `var(${status === 'failed' ? '--danger' : '--amber'})`, background: `var(${status === 'failed' ? '--danger-bg' : '--amber-bg'})` }}>
                {item.statusText}
              </span>
            )}
            {!open && redNames.length > 0 && status !== 'failed' && (
              <span className="inline-flex min-w-0 shrink items-center gap-1 rounded px-1 text-[11px] font-semibold"
                style={{ color: 'var(--danger)', background: 'var(--danger-bg)' }} data-flow-red-columns={redNames.length}
                title={redNames.join(', ')}>
                <span className="size-1.5 shrink-0 rounded-full" style={{ background: 'var(--danger)' }} />
                <span className="truncate">{redNames[0]}</span>{redNames.length > 1 && <span className="shrink-0">+{redNames.length - 1}</span>}
              </span>
            )}
          </span>
        </span>
        {!!item.ports?.length && (open ? <ChevronDown aria-hidden="true" className="mt-1 size-4 shrink-0 text-muted-foreground" />
          : <ChevronRight aria-hidden="true" className="mt-1 size-4 shrink-0 text-muted-foreground" />)}
      </div>
      {open && !!item.ports?.length && (
        <ul className="m-0 list-none border-t px-0 py-1" aria-label={`Columns of ${item.label}`}>
          {ports.map((p) => {
            const isRed = red.has(p.id)
            const tone = isRed ? '--danger' : p.status === 'normal' ? null : STATUS_VAR[p.status]
            const on = !!hot?.has(p.id)
            return (
              <li key={p.id} className={cn('relative flex items-center gap-1.5 px-3 text-[11.5px] transition-opacity', hot && !on && 'opacity-40')}
                style={{ height: PORT_H, background: on ? 'color-mix(in srgb, var(--brand) 14%, transparent)' : undefined }}
                data-flow-port={p.id} data-flow-status={p.status} data-flow-red={isRed ? 'true' : undefined}
                data-flow-on={hot ? (on ? 'true' : 'false') : undefined}
                onMouseEnter={() => onPortHover(item.id, p.id)} onMouseLeave={() => onPortHover(null, null)}>
                <Handle type="target" position={Position.Left} id={`in:${p.id}`} isConnectable={false} />
                <Handle type="source" position={Position.Right} id={`out:${p.id}`} isConnectable={false} />
                <span className={cn('size-1.5 shrink-0 rounded-full', on && 'size-2')} style={{ background: tone ? `var(${tone})` : 'var(--blue)' }} />
                <span className={cn('truncate', on ? 'font-semibold' : 'font-medium', !tone && 'text-foreground')}
                  style={tone ? { color: `var(${tone})` } : undefined} title={p.label}>{p.label}</span>
                {p.badges?.map((b) => (onBadge ? (
                  <button key={b} type="button" className="nodrag nopan rounded px-1 text-[10px] font-semibold hover:underline"
                    style={{ color: 'var(--danger)', background: 'var(--danger-bg)' }} data-flow-badge={b}
                    aria-label={`${b} on ${p.label}: show the failed records`} title="Show the failed records"
                    onClick={(e) => { e.stopPropagation(); onBadge(item, p, b) }} onDoubleClick={(e) => e.stopPropagation()}>{b}</button>
                ) : <span key={b} className="rounded px-1 text-[10px] font-semibold" style={{ color: 'var(--danger)', background: 'var(--danger-bg)' }}>{b}</span>))}
                {p.sub && <span className="ml-auto truncate font-mono text-[10.5px] text-muted-foreground">{p.sub}</span>}
              </li>
            )
          })}
          {(item.ports.length > ports.length || (allPorts && item.ports.length > PORTS_SHOWN)) && (
            <li className="px-3" style={{ height: PORT_H, lineHeight: `${PORT_H}px` }}>
              <button type="button" className="nodrag nopan text-[11px] font-medium text-primary hover:underline" data-flow-all-ports={item.id}
                onClick={(e) => { e.stopPropagation(); onAllPorts(item.id) }} onDoubleClick={(e) => e.stopPropagation()}>
                {allPorts ? 'Show fewer columns' : `+ ${item.ports.length - ports.length} more columns`}
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  )
})

const Stage = memo(function Stage({ data }: NodeProps<Node<{ label: string; order: number }, 'stage'>>) {
  return (
    <div className="lineage-card text-[11px] font-semibold tracking-[.08em] text-muted-foreground uppercase"
      style={{ width: CARD_W, animationDelay: `${data.order * 110}ms` }} data-flow-stage={data.label}>{data.label}</div>
  )
})

interface LineData extends Record<string, unknown> { status: string; dashed: boolean; red: boolean; flow: boolean }

/** A curved line; a line on the red path or the hovered path also gets a flowing dash on top (CSS, none when the
 *  browser asks for reduced motion), so its own solid / dashed look stays readable. */
const Line = memo(function Line({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, markerEnd, style, data }:
  EdgeProps<Edge<LineData, 'line'>>) {
  const [d] = getBezierPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition })
  return (
    <>
      <BaseEdge id={id} path={d} markerEnd={markerEnd} style={style} />
      {data?.flow && <path d={d} className="lineage-flow-dash" style={{ strokeWidth: style?.strokeWidth }} />}
    </>
  )
})

const NODE_TYPES = { card: Card, stage: Stage }
const EDGE_TYPES = { line: Line }

export default function LineageFlow(props: LineageFlowProps) {
  return (
    <ReactFlowProvider>
      <Flow {...props} />
    </ReactFlowProvider>
  )
}

function Flow({ graph, types, compact = false, height, statusText = { failed: 'Failed', warning: 'Warning' },
  lineLegend, redText, moreText = 'Load the steps', notes, toolbar, busy = null, onBadge, onCount, onRecentre, onMore, foldLegend = false }: LineageFlowProps) {
  const [legendOpen, setLegendOpen] = useState(!foldLegend)
  const index = useMemo(() => portIndex(graph.portLinks), [graph])
  const red = useMemo(() => failedPath(graph, index), [graph, index])
  const redPorts = useMemo(() => portsByItem(red), [red])
  const [direction, setDirection] = useState<FlowDirection>('both')
  const [hovered, setHovered] = useState<string | null>(null)
  const [hoveredPort, setHoveredPort] = useState<{ item: string; port: string } | null>(null)
  const [allPortsOf, setAllPortsOf] = useState<Set<string>>(new Set()) // cards showing every row
  // the full-size diagram starts with the cards that carry a failed row opened (when only a few), so the red rows show
  const [open, setOpen] = useState<Set<string>>(() => {
    if (compact) return new Set()
    const ids = graph.items.filter((i) => i.ports?.length && redPorts.has(i.id)).map((i) => i.id)
    return new Set(ids.length <= AUTO_OPEN_MOST ? ids : [])
  })
  const [openGroups, setOpenGroups] = useState<Set<number>>(new Set())
  const [moved, setMoved] = useState<Map<string, { x: number; y: number }>>(new Map()) // cards dragged by hand
  const flow = useReactFlow()

  const shown = useMemo(() => groupItems(byDirection(graph, direction), openGroups), [graph, direction, openGroups])
  const portLinks = useMemo(() => shown.portLinks.filter((l) => open.has(l.from) || open.has(l.to)), [shown, open])
  const linkedPorts = useMemo(() => {
    const out = new Map<string, Set<string>>()
    const add = (item: string, port?: string) => { if (port) out.set(item, new Set([...(out.get(item) ?? []), port])) }
    for (const l of shown.portLinks) { add(l.from, l.fromPort); add(l.to, l.toPort) }
    return out
  }, [shown])
  const ports = useMemo(() => new Map(shown.items.map((i) => [i.id, shownPorts(i, linkedPorts.get(i.id) ?? NO_PORTS, redPorts.get(i.id), allPortsOf.has(i.id))])),
    [shown, linkedPorts, redPorts, allPortsOf])
  const placed = useMemo(() => layout(shown, (i) => cardHeight(i, open.has(i.id), ports.get(i.id)?.length ?? 0)), [shown, open, ports])
  const redPairs = useMemo(() => shownPairs(red.pairs, shown.items), [red, shown])
  // a hovered row: its full lineage through every card; else a hovered card: the path through the card
  const colPath = useMemo(() => (hoveredPort ? columnPath(hoveredPort.item, hoveredPort.port, index) : null), [hoveredPort, index])
  const colPorts = useMemo(() => (colPath ? portsByItem(colPath) : null), [colPath])
  const colPairs = useMemo(() => (colPath ? shownPairs(colPath.pairs, shown.items) : null), [colPath, shown])
  const path = useMemo(() => (!colPath && hovered ? pathThrough(hovered, shown.links) : null), [colPath, hovered, shown])
  const itemOf = useMemo(() => new Map(shown.items.map((i) => [i.id, i])), [shown])
  const startItem = graph.items.find((i) => i.id === graph.start)

  const onAllPorts = useCallback((id: string) => {
    setAllPortsOf((now) => { const n = new Set(now); if (n.has(id)) n.delete(id); else n.add(id); return n })
  }, [])

  const onPortHover = useCallback((item: string | null, port: string | null) => {
    setHoveredPort((now) => (!item || !port ? null : now?.item === item && now.port === port ? now : { item, port }))
  }, [])

  // the cards' contents; the positions come apart (below), so dragging a card does not draw the other cards again
  const cardData = useMemo(() => new Map(shown.items.map((item) => {
    const data: CardData = {
      item, type: item.type === 'group' ? GROUP : types[item.type] ?? GROUP, start: item.id === graph.start, open: open.has(item.id),
      ports: ports.get(item.id) ?? [], red: redPorts.get(item.id) ?? NO_PORTS,
      hot: colPorts ? colPorts.get(item.id) ?? NO_PORTS : null,
      dim: colPath ? !colPath.items.has(item.id) : !!path && !path.ids.has(item.id),
      order: placed.at.get(item.id)?.column ?? 0, busy: busy === item.id, moreText, allPorts: allPortsOf.has(item.id), onAllPorts, onBadge, onCount, onMore, onPortHover,
    }
    return [item.id, data] as const
  })), [shown, types, graph.start, open, ports, redPorts, colPorts, colPath, path, placed, busy, moreText, allPortsOf, onAllPorts, onBadge, onCount, onMore, onPortHover])

  const nodes = useMemo<Node[]>(() => {
    const cards: Node[] = shown.items.map((item) => {
      const at = placed.at.get(item.id)!
      return { id: item.id, type: 'card', position: moved.get(item.id) ?? { x: at.x, y: at.y }, data: cardData.get(item.id)!,
        draggable: true, connectable: false, selectable: true, width: CARD_W, height: at.h, ariaLabel: `${item.label}` }
    })
    const labels = new Map(shown.stages.map((s) => [s.rank, s.label]))
    const heads: Node[] = placed.columns.map((c, n) => ({
      id: `stage:${c.rank}`, type: 'stage', position: { x: c.x, y: c.top - 34 }, draggable: false, selectable: false,
      focusable: false, connectable: false, data: { label: labels.get(c.rank) ?? '', order: n },
    }))
    return [...heads, ...cards]
  }, [shown, placed, cardData, moved])

  const onNodesChange = useCallback((changes: NodeChangeset<Node>) => {
    const dragged = changes.getByType('position').flatMap((c) => (c.position && !c.id.startsWith('stage:') ? [{ id: c.id, at: c.position }] : []))
    if (!dragged.length) return
    setMoved((now) => {
      const next = new Map(now)
      for (const d of dragged) next.set(d.id, { x: d.at.x, y: d.at.y })
      return next
    })
  }, [])

  const edges = useMemo<Edge[]>(() => {
    const line = (l: FlowLink, port: boolean): Edge => {
      const pair = `${l.from}>${l.to}`
      const isRed = port ? red.links.has(l.id) : redPairs.has(pair)
      const onCol = !!colPath && (port ? colPath.links.has(l.id) : !!colPairs?.has(pair))
      const on = colPath ? onCol : !path || path.links.has(l.id) || (port && path.ids.has(l.from) && path.ids.has(l.to))
      const tone = isRed ? '--danger' : onCol ? '--brand' : STATUS_LINE[l.status]
      const colour = cssColour(tone)
      const base = port ? 1.5 : 2
      return {
        id: `${port ? 'p' : 'n'}:${l.id}`, source: l.from, target: l.to,
        sourceHandle: port && open.has(l.from) && ports.get(l.from)?.some((p) => p.id === l.fromPort) ? `out:${l.fromPort}` : 'out',
        targetHandle: port && open.has(l.to) && ports.get(l.to)?.some((p) => p.id === l.toPort) ? `in:${l.toPort}` : 'in',
        type: 'line', selectable: false, focusable: false,
        markerEnd: { type: MarkerType.ArrowClosed, color: colour, width: 14, height: 14 },
        style: { stroke: colour, strokeWidth: onCol ? base + 1.5 : isRed ? base + 0.5 : base, strokeDasharray: l.dashed ? '6 4' : undefined, opacity: on ? 1 : 0.12 },
        data: { status: l.status, dashed: !!l.dashed, red: isRed, flow: on && (isRed || onCol) },
        className: cn(`lineage-${port ? 'port' : 'item'}-link`, isRed && 'lineage-red-link', onCol && 'lineage-on-link'),
        domAttributes: {
          'data-flow-edge': l.id, 'data-flow-red': isRed ? 'true' : undefined,
          'data-flow-on': colPath || path ? (on ? 'true' : 'false') : undefined,
        } as Edge['domAttributes'],
      }
    }
    return [...shown.links.map((l) => line(l, false)), ...portLinks.map((l) => line(l, true))]
  }, [shown, portLinks, path, colPath, colPairs, red, redPairs, open, ports])

  // fit again when the cards change (a direction, a group opened, more steps loaded)
  const shape = `${direction}|${shown.items.map((i) => i.id).join(',')}`
  useEffect(() => {
    const t = window.setTimeout(() => { void flow.fitView({ padding: 0.12, duration: 250 }) }, 60)
    return () => window.clearTimeout(t)
  }, [shape, flow])

  const missing = !shown.links.length && startItem
    ? direction === 'backward' ? `The catalog has no link before ${startItem.label}.`
      : direction === 'forward' ? `The catalog has no link after ${startItem.label}.`
        : `The catalog has no link for ${startItem.label}.`
    : null
  const typesShown = [...new Set(graph.items.map((i) => i.type))].filter((t) => types[t])
  const withPorts = shown.items.filter((i) => i.ports?.length).map((i) => i.id)
  const allOpen = withPorts.length > 0 && withPorts.every((id) => open.has(id))

  function click(id: string) {
    const item = itemOf.get(id)
    if (!item) return
    if (item.group) { setOpenGroups((g) => new Set([...g, item.stage])); return }
    if (!item.ports?.length) return
    // a click opens / closes the card's rows (22-Dec owner: no side panel)
    setOpen((o) => {
      const n = new Set(o)
      if (n.has(id)) n.delete(id); else n.add(id)
      return n
    })
  }

  function resetLayout() {
    setMoved(new Map())
    window.setTimeout(() => { void flow.fitView({ padding: 0.12, duration: 250 }) }, 60)
  }

  const toolButton = 'inline-flex h-8 items-center gap-1.5 rounded-lg border bg-card px-2.5 text-xs font-medium hover:bg-accent disabled:cursor-default disabled:opacity-50 disabled:hover:bg-card'
  return (
    <div className="flex flex-col gap-2" data-lineage-flow="" data-compact={compact ? 'true' : undefined}>
      <div className="flex flex-wrap items-center gap-2">
        <Segmented aria-label="Direction">
          {(['backward', 'forward', 'both'] as const).map((d) => (
            <SegmentedItem key={d} pressed={direction === d} onClick={() => setDirection(d)}
              title={d === 'backward' ? 'Where it came from' : d === 'forward' ? 'Where it went' : 'Both ways'}>
              {d === 'backward' ? 'Backward' : d === 'forward' ? 'Forward' : 'Both'}
            </SegmentedItem>
          ))}
        </Segmented>
        <button type="button" onClick={() => void flow.fitView({ padding: 0.12, duration: 250 })} className={toolButton}>
          <Maximize aria-hidden="true" className="size-3.5" />Fit to screen
        </button>
        <button type="button" onClick={resetLayout} disabled={!moved.size} className={toolButton} data-flow-reset=""
          title="Put every card back in its place">
          <RotateCcw aria-hidden="true" className="size-3.5" />Reset layout
        </button>
        {withPorts.length > 0 && (
          <button type="button" aria-pressed={allOpen} className={toolButton} data-flow-all-columns=""
            onClick={() => setOpen(allOpen ? new Set() : new Set([...open, ...withPorts]))}>
            <Columns3 aria-hidden="true" className="size-3.5" />{allOpen ? 'Hide columns' : 'Show columns'}
          </button>
        )}
        {foldLegend && (
          <button type="button" aria-pressed={legendOpen} className={toolButton} data-flow-legend-button=""
            onClick={() => setLegendOpen((o) => !o)}>
            <Info aria-hidden="true" className="size-3.5" />Legend
          </button>
        )}
        <span className="ml-auto flex items-center gap-2">{toolbar}</span>
      </div>
      {notes?.map((n) => <p key={n} className="m-0 text-[12px] text-muted-foreground" data-flow-note="">{n}</p>)}
      {missing && <p className="m-0 rounded-lg border border-dashed px-3 py-2 text-[12.5px] text-muted-foreground" role="status" data-flow-missing="">{missing}</p>}
      <div className="lineage-flow relative overflow-hidden rounded-xl border bg-surface-2"
        style={{ height: height ?? (compact ? 400 : 640), background: 'var(--surface-2)' }}>
        <ReactFlow nodes={nodes} edges={edges} nodeTypes={NODE_TYPES} edgeTypes={EDGE_TYPES} fitView fitViewOptions={{ padding: 0.12 }}
          minZoom={0.2} maxZoom={2} nodesDraggable nodesConnectable={false} selectNodesOnDrag={false} zoomOnDoubleClick={false}
          zoomOnScroll={!compact} preventScrolling={!compact} panOnScroll={compact}
          forceColorMode={typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'}
          onNodesChange={onNodesChange}
          onNodeClick={(_e, n) => click(n.id)}
          onNodeDoubleClick={(_e, n) => { const item = itemOf.get(n.id); if (item?.centrable && onRecentre) onRecentre(item) }}
          onNodeMouseEnter={(_e, n) => { if (n.type === 'card' && !itemOf.get(n.id)?.group) setHovered(n.id) }}
          onNodeMouseLeave={() => { setHovered(null); setHoveredPort(null) }}
          aria-label={`Lineage of ${startItem?.label ?? 'the item'}: ${shown.items.length} cards`}>
          <Controls showInteractive={false} position="bottom-left" />
        </ReactFlow>
      </div>
      {legendOpen && <ul className="m-0 flex list-none flex-wrap items-center gap-x-4 gap-y-1.5 p-0 text-[11.5px] text-muted-foreground" aria-label="Legend" data-flow-legend="">
        {typesShown.map((t) => {
          const T = types[t]
          const Icon = T.icon
          return (
            <li key={t} className="inline-flex items-center gap-1.5">
              <span className="inline-flex size-5 items-center justify-center rounded-md" style={{ color: `var(${T.colour})`, background: `color-mix(in srgb, var(${T.colour}) 14%, transparent)` }}>
                <Icon aria-hidden="true" className="size-3" />
              </span>{T.label}
            </li>
          )
        })}
        <li className="inline-flex items-center gap-1.5"><span className="h-3 w-1 rounded" style={{ background: 'var(--danger)' }} />{statusText.failed}</li>
        <li className="inline-flex items-center gap-1.5"><span className="h-3 w-1 rounded" style={{ background: 'var(--amber)' }} />{statusText.warning}</li>
        <li className="inline-flex items-center gap-1.5"><span className="h-3 w-1 rounded" style={{ background: 'var(--line-strong)' }} />Normal</li>
        {redText && red.ports.size > 0 && (
          <li className="inline-flex items-center gap-1.5" data-flow-legend-red="">
            <svg width="26" height="6" aria-hidden="true"><line x1="0" y1="3" x2="26" y2="3" stroke="var(--danger)" strokeWidth="2.5" /></svg>{redText}
          </li>
        )}
        {lineLegend?.map((l) => (
          <li key={l.label} className="inline-flex items-center gap-1.5">
            <svg width="26" height="6" aria-hidden="true"><line x1="0" y1="3" x2="26" y2="3" stroke="currentColor" strokeWidth="2" strokeDasharray={l.dashed ? '5 3' : undefined} /></svg>{l.label}
          </li>
        ))}
        <li className="inline-flex items-center gap-1.5"><span className="rounded-full border px-1 text-[10px] font-semibold text-primary">+ more</span>the chain goes on - click to load the next steps</li>
        <li className="inline-flex items-center gap-1.5"><span className="size-3 rounded ring-2 ring-primary" />Start - the item asked about</li>
        <li className="inline-flex items-center gap-1.5" data-flow-legend-tips="">Drag a card to move it · hover a column to follow its lineage</li>
      </ul>}
    </div>
  )
}
