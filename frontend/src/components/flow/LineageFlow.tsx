// 22-Dec owner: the shared lineage diagram (React Flow) - used by the Data Catalog lineage (CatalogLineageFlow.tsx)
// and later the product trace. Left to right in fixed stage columns; each item a small card (type icon, name, one key
// fact); curved lines with an arrow; big stages fold into one "152 items" card that opens on click (never more than
// about 60 cards). Colour: one calm colour per type (legend); red = failed, amber = warning / affected, neutral = normal;
// the start item is highlighted. Hover = the full path through the item, the rest dimmed; click = the side panel (and
// the card's rows, e.g. columns, with their links); double-click = re-centre; Backward / Forward / Both; zoom, pan,
// fit to screen. Compact in the chat (sideways), full size on its own page. The pure parts: flowModel.ts.
import '@xyflow/react/dist/style.css'
import './lineageFlow.css'
import {
  Controls, type Edge, Handle, MarkerType, type Node, type NodeProps, Position, ReactFlow, ReactFlowProvider,
  useReactFlow,
} from '@xyflow/react'
import { ChevronDown, ChevronRight, Layers, type LucideIcon, Maximize, Plus, X } from 'lucide-react'
import { type ReactNode, memo, useEffect, useMemo, useState } from 'react'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { cn } from '@/lib/utils'
import {
  CARD_H, CARD_W, type FlowDirection, type FlowGraph, type FlowItem, type FlowLink, type FlowPort, PORT_H,
  byDirection, cardHeight, groupItems, layout, pathThrough, shownPorts,
} from './flowModel'

export interface FlowType { label: string; icon: LucideIcon; colour: string } // colour: a CSS variable, e.g. --blue

export interface LineageFlowProps {
  graph: FlowGraph
  types: Record<string, FlowType>
  compact?: boolean
  height?: number
  statusText?: { failed: string; warning: string }
  lineLegend?: { dashed: boolean; label: string }[]
  moreText?: string
  notes?: string[]
  toolbar?: ReactNode // e.g. "Open full size"
  busy?: string | null // the item whose next steps are loading
  renderPanel?: (item: FlowItem) => ReactNode
  onRecentre?: (item: FlowItem) => void
  onMore?: (item: FlowItem, way: 'before' | 'after') => void
}

const GROUP: FlowType = { label: 'Group', icon: Layers, colour: '--muted' }
const STATUS_VAR = { failed: '--danger', warning: '--amber', normal: '--line-strong' } as const
const STATUS_LINE = { failed: '--danger', warning: '--amber', normal: '--faint' } as const
const FALLBACK: Record<string, string> = { '--danger': '#C00000', '--amber': '#946200', '--faint': '#8B95A1', '--line-strong': '#D3D8DF' }

/** A colour variable's value now (SVG markers need a real colour; it follows the light / dark theme). */
function cssColour(name: string): string {
  if (typeof window === 'undefined') return FALLBACK[name] ?? '#888'
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || FALLBACK[name] || '#888'
}

interface CardData extends Record<string, unknown> {
  item: FlowItem
  type: FlowType
  start: boolean
  open: boolean
  ports: FlowPort[]
  linkedPorts: Set<string>
  dim: boolean
  order: number
  busy: boolean
  moreText: string
  onMore?: (item: FlowItem, way: 'before' | 'after') => void
}

const Card = memo(function Card({ data }: NodeProps<Node<CardData, 'card'>>) {
  const { item, type, start, open, ports, dim, order, busy, moreText, onMore } = data
  const Icon = type.icon
  const status = item.status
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
          <span className="flex flex-wrap items-center gap-1">
            {item.count && item.count.n > 0 && (
              <span className="rounded px-1 text-[11px] font-semibold" style={{ color: 'var(--danger)', background: 'var(--danger-bg)' }}
                data-flow-count={item.count.n}>{item.count.text}</span>
            )}
            {item.statusText && (
              <span className="rounded px-1 text-[11px] font-semibold"
                style={{ color: `var(${status === 'failed' ? '--danger' : '--amber'})`, background: `var(${status === 'failed' ? '--danger-bg' : '--amber-bg'})` }}>
                {item.statusText}
              </span>
            )}
          </span>
        </span>
        {!!item.ports?.length && (open ? <ChevronDown aria-hidden="true" className="mt-1 size-4 shrink-0 text-muted-foreground" />
          : <ChevronRight aria-hidden="true" className="mt-1 size-4 shrink-0 text-muted-foreground" />)}
      </div>
      {open && !!item.ports?.length && (
        <ul className="m-0 list-none border-t px-0 py-1" aria-label={`Columns of ${item.label}`}>
          {ports.map((p) => (
            <li key={p.id} className="relative flex items-center gap-1.5 px-3 text-[11.5px]" style={{ height: PORT_H }}
              data-flow-port={p.id} data-flow-status={p.status}>
              <Handle type="target" position={Position.Left} id={`in:${p.id}`} isConnectable={false} />
              <Handle type="source" position={Position.Right} id={`out:${p.id}`} isConnectable={false} />
              <span className="size-1.5 shrink-0 rounded-full" style={{ background: p.status === 'normal' ? 'var(--blue)' : `var(${STATUS_VAR[p.status]})` }} />
              <span className={cn('truncate font-medium', p.status === 'normal' ? 'text-foreground' : '')}
                style={p.status === 'normal' ? undefined : { color: `var(${STATUS_VAR[p.status]})` }} title={p.label}>{p.label}</span>
              {p.badges?.map((b) => <span key={b} className="rounded px-1 text-[10px] font-semibold" style={{ color: 'var(--danger)', background: 'var(--danger-bg)' }}>{b}</span>)}
              {p.sub && <span className="ml-auto truncate font-mono text-[10.5px] text-muted-foreground">{p.sub}</span>}
            </li>
          ))}
          {item.ports.length > ports.length && (
            <li className="px-3 text-[11px] text-muted-foreground" style={{ height: PORT_H, lineHeight: `${PORT_H}px` }}>
              + {item.ports.length - ports.length} more columns (see the side panel)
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

const NODE_TYPES = { card: Card, stage: Stage }

export default function LineageFlow(props: LineageFlowProps) {
  return (
    <ReactFlowProvider>
      <Flow {...props} />
    </ReactFlowProvider>
  )
}

function Flow({ graph, types, compact = false, height, statusText = { failed: 'Failed', warning: 'Warning' },
  lineLegend, moreText = 'Load the steps', notes, toolbar, busy = null, renderPanel, onRecentre, onMore }: LineageFlowProps) {
  const [direction, setDirection] = useState<FlowDirection>('both')
  const [hovered, setHovered] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [openGroups, setOpenGroups] = useState<Set<number>>(new Set())
  const flow = useReactFlow()

  const shown = useMemo(() => groupItems(byDirection(graph, direction), openGroups), [graph, direction, openGroups])
  const portLinks = useMemo(() => shown.portLinks.filter((l) => open.has(l.from) || open.has(l.to)), [shown, open])
  const linkedPorts = useMemo(() => {
    const out = new Map<string, Set<string>>()
    const add = (item: string, port?: string) => { if (port) out.set(item, new Set([...(out.get(item) ?? []), port])) }
    for (const l of shown.portLinks) { add(l.from, l.fromPort); add(l.to, l.toPort) }
    return out
  }, [shown])
  const ports = useMemo(() => new Map(shown.items.map((i) => [i.id, shownPorts(i, linkedPorts.get(i.id) ?? new Set())])), [shown, linkedPorts])
  const placed = useMemo(() => layout(shown, (i) => cardHeight(i, open.has(i.id), ports.get(i.id)?.length ?? 0)), [shown, open, ports])
  const path = useMemo(() => (hovered ? pathThrough(hovered, shown.links) : null), [hovered, shown])
  const itemOf = useMemo(() => new Map(shown.items.map((i) => [i.id, i])), [shown])
  const picked = selected ? graph.items.find((i) => i.id === selected) ?? null : null
  const startItem = graph.items.find((i) => i.id === graph.start)

  const nodes = useMemo<Node[]>(() => {
    const cards: Node[] = shown.items.map((item) => {
      const at = placed.at.get(item.id)!
      const data: CardData = {
        item, type: item.type === 'group' ? GROUP : types[item.type] ?? GROUP, start: item.id === graph.start, open: open.has(item.id),
        ports: ports.get(item.id) ?? [], linkedPorts: linkedPorts.get(item.id) ?? new Set(), dim: !!path && !path.ids.has(item.id),
        order: at.column, busy: busy === item.id, moreText, onMore,
      }
      return { id: item.id, type: 'card', position: { x: at.x, y: at.y }, data, draggable: false, connectable: false,
        selectable: true, width: CARD_W, height: at.h, ariaLabel: `${item.label}` }
    })
    const labels = new Map(shown.stages.map((s) => [s.rank, s.label]))
    const heads: Node[] = placed.columns.map((c, n) => ({
      id: `stage:${c.rank}`, type: 'stage', position: { x: c.x, y: c.top - 34 }, draggable: false, selectable: false,
      focusable: false, connectable: false, data: { label: labels.get(c.rank) ?? '', order: n },
    }))
    return [...heads, ...cards]
  }, [shown, placed, types, graph.start, open, ports, linkedPorts, path, busy, moreText, onMore])

  const edges = useMemo<Edge[]>(() => {
    const line = (l: FlowLink, port: boolean): Edge => {
      const colour = cssColour(STATUS_LINE[l.status])
      const on = !path || path.links.has(l.id) || (port && path.ids.has(l.from) && path.ids.has(l.to))
      const fromOpen = port && open.has(l.from) && ports.get(l.from)?.some((p) => p.id === l.fromPort)
      const toOpen = port && open.has(l.to) && ports.get(l.to)?.some((p) => p.id === l.toPort)
      return {
        id: `${port ? 'p' : 'n'}:${l.id}`, source: l.from, target: l.to,
        sourceHandle: fromOpen ? `out:${l.fromPort}` : 'out', targetHandle: toOpen ? `in:${l.toPort}` : 'in',
        type: 'default', selectable: false, focusable: false,
        markerEnd: { type: MarkerType.ArrowClosed, color: colour, width: 14, height: 14 },
        style: { stroke: colour, strokeWidth: port ? 1.5 : 2, strokeDasharray: l.dashed ? '6 4' : undefined, opacity: on ? 1 : 0.12 },
        data: { status: l.status, dashed: !!l.dashed },
        className: `lineage-${port ? 'port' : 'item'}-link`,
      }
    }
    return [...shown.links.map((l) => line(l, false)), ...portLinks.map((l) => line(l, true))]
  }, [shown, portLinks, path, open, ports])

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
  const pickedNoPortLinks = picked && open.has(picked.id) && picked.ports?.length
    && !graph.portLinks.some((l) => l.from === picked.id || l.to === picked.id)
  const typesShown = [...new Set(graph.items.map((i) => i.type))].filter((t) => types[t])

  function click(id: string) {
    const item = itemOf.get(id)
    if (!item) return
    if (item.group) { setOpenGroups((g) => new Set([...g, item.stage])); return }
    setSelected(id)
    if (item.ports?.length) setOpen((o) => { const n = new Set(o); if (n.has(id)) n.delete(id); else n.add(id); return n })
  }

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
        <button type="button" onClick={() => void flow.fitView({ padding: 0.12, duration: 250 })}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border bg-card px-2.5 text-xs font-medium hover:bg-accent">
          <Maximize aria-hidden="true" className="size-3.5" />Fit to screen
        </button>
        <span className="ml-auto flex items-center gap-2">{toolbar}</span>
      </div>
      {notes?.map((n) => <p key={n} className="m-0 text-[12px] text-muted-foreground" data-flow-note="">{n}</p>)}
      {missing && <p className="m-0 rounded-lg border border-dashed px-3 py-2 text-[12.5px] text-muted-foreground" role="status" data-flow-missing="">{missing}</p>}
      <div className="lineage-flow relative overflow-hidden rounded-xl border bg-surface-2"
        style={{ height: height ?? (compact ? 400 : 640), background: 'var(--surface-2)' }}>
        <ReactFlow nodes={nodes} edges={edges} nodeTypes={NODE_TYPES} fitView fitViewOptions={{ padding: 0.12 }}
          minZoom={0.2} maxZoom={2} nodesDraggable={false} nodesConnectable={false} zoomOnDoubleClick={false}
          zoomOnScroll={!compact} preventScrolling={!compact} panOnScroll={compact}
          forceColorMode={typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'}
          onNodeClick={(_e, n) => click(n.id)}
          onNodeDoubleClick={(_e, n) => { const item = itemOf.get(n.id); if (item?.centrable && onRecentre) onRecentre(item) }}
          onNodeMouseEnter={(_e, n) => { if (n.type === 'card' && !itemOf.get(n.id)?.group) setHovered(n.id) }}
          onNodeMouseLeave={() => setHovered(null)}
          onPaneClick={() => setSelected(null)}
          aria-label={`Lineage of ${startItem?.label ?? 'the item'}: ${shown.items.length} cards`}>
          <Controls showInteractive={false} position="bottom-left" />
        </ReactFlow>
        {picked && (
          <aside className="absolute inset-y-2 right-2 z-10 flex flex-col gap-2 overflow-auto rounded-xl border bg-card p-3 shadow-lg"
            style={{ width: compact ? 260 : 320 }} aria-label={`Details of ${picked.label}`} data-flow-panel={picked.id}>
            <div className="flex items-start gap-2">
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-[14px] font-semibold text-heading" title={picked.label}>{picked.label}</span>
                <span className="text-[11.5px] text-muted-foreground">{types[picked.type]?.label ?? picked.type}{picked.fact ? ` · ${picked.fact}` : ''}</span>
              </span>
              <button type="button" onClick={() => setSelected(null)} aria-label="Close the details"
                className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground"><X aria-hidden="true" className="size-4" /></button>
            </div>
            {picked.centrable && onRecentre && picked.id !== graph.start && (
              <button type="button" onClick={() => onRecentre(picked)}
                className="self-start rounded-lg border px-2.5 py-1 text-xs font-medium hover:bg-accent">Centre the lineage here</button>
            )}
            {pickedNoPortLinks && <p className="m-0 text-[12px] text-muted-foreground" data-flow-no-port-links="">The catalog has no column links for this item.</p>}
            {renderPanel?.(picked)}
          </aside>
        )}
      </div>
      <ul className="m-0 flex list-none flex-wrap items-center gap-x-4 gap-y-1.5 p-0 text-[11.5px] text-muted-foreground" aria-label="Legend" data-flow-legend="">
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
        {lineLegend?.map((l) => (
          <li key={l.label} className="inline-flex items-center gap-1.5">
            <svg width="26" height="6" aria-hidden="true"><line x1="0" y1="3" x2="26" y2="3" stroke="currentColor" strokeWidth="2" strokeDasharray={l.dashed ? '5 3' : undefined} /></svg>{l.label}
          </li>
        ))}
        <li className="inline-flex items-center gap-1.5"><span className="rounded-full border px-1 text-[10px] font-semibold text-primary">+ more</span>the chain goes on - click to load the next steps</li>
        <li className="inline-flex items-center gap-1.5"><span className="size-3 rounded ring-2 ring-primary" />Start - the item asked about</li>
      </ul>
    </div>
  )
}
