// 28-Dec: the page now draws `around` (graphOption.planAround): the middle card, one card for each group beside it; no bands, no "+N more".
// The Knowledge graph drawing (loaded lazily with ECharts, like the answer charts). 09-Dec: a tree from top to
// bottom (graphOption.ts / graphLayout.ts): the selected node a big card at the top, under it one band of cards per
// kind of link. A click selects a card (the top one too: its details); a double-click goes into a card, on the top
// card it goes back one step (GraphPage decides). "+N more" shows the rest of its band here, "Show fewer" folds it
// again (only for this top node), "See all" opens the Browse list of that band (onSeeAll). Download PNG.
// The box is as tall as the tree needs (at least the old 580 px, a phone 440; at most MAX_TALL / MAX_TALL_NARROW -
// a taller tree is drawn smaller, down to MIN_SCALE, and can be zoomed); in full screen it is the screen's height.
// The mouse wheel zooms only on the cards (the box around them, NEAR px wider): on the empty space around them the
// page scrolls as usual - in full screen too (05-Nov). The three small buttons at the top right of the box zoom in,
// zoom out and reset the view; Fit (in the header) resets it too: the whole tree framed again.
// The card around it is Tailwind CSS + shadcn/ui (Card, Button, Spinner), like the rest of the Knowledge graph page.
// 10-Dec: pathTypes = the types of the path's steps (the page's path is a filter): "See all" is offered for every
// band the path still allows, and the top card of a path that ended / has no sales says so (graphOption.topLines).
// The colours follow the theme (light / dark): when it changes the option is built again and the view (the zoom,
// what is in the middle) stays as the user left it - the same when a card is selected or a band opened.
import { Download, Maximize, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import type { GraphData } from '../components/graphData'
import type { GraphNodeType } from '../types'
import { NARROW, downloadPng, pngName, readColours, wantsMotion } from './chartOption'
import ConnectionLines2D from './connectionLines2d'
import EChart from './EChart'
import type { EChartsType } from './echarts'
import './echartsGraph'
import { fullStop } from './graphLook'
import { buildGraphOption, describeGraph, planTree, treeHeight } from './graphOption'
import useThemeName from './useThemeName'
import './chart.css'

export interface GraphChartProps {
  data: GraphData
  center: string | null
  selected: string | null
  title: string // above the graph and in the PNG
  subtitle?: string // a second line in the PNG ('Only for: Sakura')
  note?: ReactNode // beside the title: what the picture is narrowed to, and the way to the whole card
  onSelect: (id: string) => void
  onOpen: (id: string) => void
  onSeeAll?: (band: string) => void // "See all": the Browse list of that band within the top node
  totals?: Record<string, number> // how many links each band of the top node has in all
  pathTypes?: GraphNodeType[] // 10-Dec: the types of the path's steps
  height?: number // full screen: the graph as tall as the screen
  around?: boolean // 28-Dec: the center in the middle, the other cards beside it (graphOption.planAround)
  pointed?: string | null // ... and the one pointed at outside the picture (the panel's row): its line is stronger
}

const NEAR = 110 // px around the cards' middles where the mouse wheel still zooms (about half a card)
export const ZOOM_STEP = 1.25 // one press of + (and of -: 1 / 1.25)
export const MAX_TALL = 1000 // px: the box grows with the tree up to this (then the tree is drawn smaller)
export const MAX_TALL_NARROW = 680
const LEAST_AROUND = 320 // px: the lowest box of a card with its connections

/** The node id of an ECharts mouse event ('' for an edge or the background). */
function nodeId(params: unknown): string {
  const p = params as { dataType?: string; data?: { id?: unknown } } | null
  return p && p.dataType === 'node' && typeof p.data?.id === 'string' ? p.data.id : ''
}

/** What a click on this id is: a node of the graph, an extra card of a band ("+N more", "Show fewer", "See all")
 *  or a part of the drawing that does nothing (a caption, a joint of the lines). */
export function clickTarget(id: string): { kind: 'node' | 'more' | 'less' | 'all' | 'none'; band: string } {
  const at = id.indexOf(':')
  const head = at > 0 ? id.slice(0, at) : ''
  if (head === 'more' || head === 'less' || head === 'all') return { kind: head, band: id.slice(at + 1) }
  if (!id || head === 'cap' || head === 'j') return { kind: 'none', band: '' }
  return { kind: 'node', band: '' }
}

/** Where each node is drawn now (ECharts' own layout); empty when it cannot be read. */
function positions(chart: EChartsType | null): Map<string, [number, number]> {
  const found = new Map<string, [number, number]>()
  try {
    const model = (chart as unknown as { getModel?: () => any })?.getModel?.()
    const series = model?.getSeriesByIndex?.(0)
    const data = series?.getData?.()
    data?.each?.((index: number) => {
      const at = data.getItemLayout(index)
      if (Array.isArray(at) && Number.isFinite(at[0]) && Number.isFinite(at[1])) found.set(data.getId(index), [at[0], at[1]])
    })
  } catch {
    // a chart without a layout yet: every node gets a new place
  }
  return found
}

/** The zoom and the middle of the view as the user left them (ECharts keeps both on the series); {} when the
 *  graph was not zoomed or moved, or the chart cannot say. */
function viewOf(chart: EChartsType | null): { zoom?: number; at?: number[] } {
  try {
    const series = (chart?.getOption?.() as { series?: { zoom?: unknown; center?: unknown }[] } | undefined)?.series?.[0]
    const zoom = Number(series?.zoom)
    const at = series?.center
    return {
      ...(Number.isFinite(zoom) && zoom > 0 && zoom !== 1 ? { zoom } : {}),
      ...(Array.isArray(at) && at.length === 2 && at.every((n) => Number.isFinite(Number(n))) ? { at: at.map(Number) } : {}),
    }
  } catch {
    return {}
  }
}

interface Box { left: number; top: number; right: number; bottom: number }

/** The box around the dots on the screen now, in px of the chart (after any zoom and pan); null when unknown. */
function dotsBox(chart: EChartsType): Box | null {
  let box: Box | null = null
  try {
    for (const at of positions(chart).values()) {
      const [x, y] = chart.convertToPixel({ seriesIndex: 0 }, at) as number[]
      if (!Number.isFinite(x) || !Number.isFinite(y)) continue
      box = box ? { left: Math.min(box.left, x), top: Math.min(box.top, y), right: Math.max(box.right, x), bottom: Math.max(box.bottom, y) }
        : { left: x, top: y, right: x, bottom: y }
    }
  } catch {
    return null
  }
  return box
}

// what the chart shows now: for the same graph the next option keeps the view
interface Shown { data: GraphData; center: string | null; fits: number; width: number }

export default function GraphChart({
  data, center, selected, title, subtitle = '', note = null, onSelect, onOpen, onSeeAll, totals, pathTypes, height, around, pointed = null,
}: GraphChartProps) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const chart = useRef<EChartsType | null>(null)
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  // the bands opened with "+N more" - for this top node only (another one starts folded)
  const [opened, setOpened] = useState<{ center: string | null; bands: string[] }>({ center, bands: [] })
  const expanded = useMemo(() => (opened.center === center ? opened.bands : []), [opened, center])
  const toggleBand = useCallback((band: string, open: boolean) => setOpened((old) => {
    const bands = old.center === center ? old.bands.filter((key) => key !== band) : []
    return { center, bands: open ? [...bands, band] : bands }
  }), [center])
  const handlers = useRef({ onSelect, onOpen, onSeeAll, toggleBand })
  handlers.current = { onSelect, onOpen, onSeeAll, toggleBand }
  // as tall as the tree needs, within the limits (full screen: the screen's height; around: no higher than its cards)
  const tall = useMemo(() => height ?? Math.min(narrow ? MAX_TALL_NARROW : MAX_TALL,
    Math.max(around ? LEAST_AROUND : narrow ? 440 : 580, treeHeight(data, { center, narrow, width, expanded, totals, pathTypes, around }))),
  [height, data, center, narrow, width, expanded, totals, pathTypes, around])
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [fits, setFits] = useState(0) // each Fit / reset: a new option (zoom 1, the whole tree framed)
  const box = useRef<HTMLDivElement>(null)
  const shown = useRef<Shown | null>(null) // set once an option is given to the chart

  const option = useMemo(() => {
    const last = shown.current
    // the same graph drawn again (the theme, a selection, a band opened): the view stays as the user left it; new
    // nodes, another node at the top, another width and Fit start at normal zoom, the whole tree framed
    const sameView = last !== null && last.center === center && last.data === data && last.fits === fits && last.width === width
    return buildGraphOption(data, colours, {
      center, narrow, width, height: tall, selected, expanded, totals, pathTypes, around,
      ...(sameView ? viewOf(chart.current) : {}),
    })
  }, [data, colours, center, narrow, width, tall, fits, selected, expanded, totals, pathTypes, around])

  useEffect(() => {
    shown.current = { data, center, fits, width }
  }, [option]) // eslint-disable-line react-hooks/exhaustive-deps -- the values this option was built from

  // a wheel away from the dots never reaches ECharts (it listens inside this box), so the page scrolls instead
  // of the graph zooming out. Nothing is prevented here: the browser scrolls as usual.
  useEffect(() => {
    const outer = box.current
    if (!outer) return
    const wheel = (event: Event) => {
      const made = chart.current
      const dots = made && dotsBox(made)
      if (!made || !dots) return // where the dots are is not known: ECharts zooms, as before
      const rect = (made.getDom?.() ?? outer).getBoundingClientRect()
      const { clientX, clientY } = event as MouseEvent
      const x = clientX - rect.left
      const y = clientY - rect.top
      const near = x >= dots.left - NEAR && x <= dots.right + NEAR && y >= dots.top - NEAR && y <= dots.bottom + NEAR
      if (!near) event.stopPropagation()
    }
    const how = { capture: true, passive: true }
    outer.addEventListener('wheel', wheel, how)
    outer.addEventListener('mousewheel', wheel, how) // older browsers
    return () => {
      outer.removeEventListener('wheel', wheel, how)
      outer.removeEventListener('mousewheel', wheel, how)
    }
  }, [])

  // 28-Dec: the lines to the cards around the middle one: drawn on the chart's canvas once the option is given to it; they grow
  // when another view opens. The line of the card under the mouse, pointed at in the panel or selected is stronger
  const lines = useRef<ConnectionLines2D | null>(null)
  const grownFor = useRef('')
  const hovered = useRef<string | null>(null)
  const mark = useRef(() => {})
  mark.current = () => lines.current?.mark([hovered.current, pointed, selected].find((id) => id && id !== center) ?? null, wantsMotion())
  useEffect(() => {
    if (!around || !lines.current || !width) return
    const { curves = [] } = planTree(data, { center, narrow, width, height: tall, around })
    const view = [center, ...curves.map((one) => one.id)].join('|')
    lines.current.set(curves, colours, grownFor.current !== view && wantsMotion())
    grownFor.current = view
    mark.current()
  }, [option]) // eslint-disable-line react-hooks/exhaustive-deps -- drawn again with every option
  useEffect(() => { mark.current() }, [pointed, selected])
  // the box pointed at in the panel (the mouse or the keyboard on its row) is lifted too
  useEffect(() => {
    const made = chart.current
    const dataIndex = around && pointed ? planTree(data, { center, narrow, width, around }).cards.findIndex((card) => card.id === pointed) : -1
    if (!made || dataIndex < 0) return
    made.dispatchAction({ type: 'highlight', seriesIndex: 0, dataIndex })
    return () => { if (chart.current === made) made.dispatchAction({ type: 'downplay', seriesIndex: 0, dataIndex }) }
  }, [pointed, option]) // eslint-disable-line react-hooks/exhaustive-deps -- (highlighted again with every option)

  const onReady = useCallback((made: EChartsType | null) => {
    chart.current = made
    if (!made) lines.current?.dispose()
    lines.current = made && around && typeof made.getZr === 'function' ? new ConnectionLines2D(made) : null
    for (const [name, on] of [['mouseover', true], ['mouseout', false]] as const) {
      made?.on(name, (params: unknown) => {
        hovered.current = on ? nodeId(params) || null : null
        mark.current()
      })
    }
    made?.on('dblclick', (params: unknown) => {
      const id = nodeId(params)
      if (clickTarget(id).kind === 'node') handlers.current.onOpen(id)
    })
  }, [around])

  const onClick = useCallback((params: unknown) => {
    const id = nodeId(params)
    const { kind, band } = clickTarget(id)
    if (kind === 'node') handlers.current.onSelect(id)
    else if (kind === 'more' || kind === 'less') handlers.current.toggleBand(band, kind === 'more')
    else if (kind === 'all') handlers.current.onSeeAll?.(band)
  }, [])

  // + and -: ECharts' own zoom (what the wheel does), around the middle of the box
  const zoomBy = (factor: number) => {
    const made = chart.current
    if (!made) return
    const size = box.current?.getBoundingClientRect()
    made.dispatchAction({
      type: 'graphRoam', seriesIndex: 0, zoom: factor,
      originX: (made.getWidth?.() || size?.width || 0) / 2, originY: (made.getHeight?.() || size?.height || 0) / 2,
    })
  }
  const fit = () => setFits((n) => n + 1)

  const save = () => {
    if (!chart.current) return
    setSaving(true)
    setSaveError('')
    downloadPng(chart.current, pngName(title || 'knowledge_graph'), title, subtitle, colours)
      .catch(() => setSaveError('The PNG could not be made in this browser.'))
      .finally(() => setSaving(false))
  }

  const centerLabel = data.nodes.find((node) => node.id === center)?.label ?? 'the search'
  const selectedLabel = data.nodes.find((node) => node.id === selected)?.label
  return (
    <Card className="px-4 pt-3 pb-3 max-[700px]:px-2.5">
      <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 text-[13.5px] font-semibold text-heading [overflow-wrap:anywhere]">{title}</div>
        {note}
        <span className="ml-auto flex items-center gap-1.5 max-[700px]:ml-0">
          <Button type="button" variant="outline" size="sm" onClick={fit} title="The whole tree in the box again">
            <Maximize aria-hidden="true" />Fit
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={save} aria-busy={saving || undefined}
            className={cn(saving && 'pointer-events-none opacity-80')}>
            {saving ? <Spinner /> : <Download aria-hidden="true" />}Download PNG
          </Button>
        </span>
      </div>
      {/* the drawing box: a soft, very light background (the app's --surface-2); the zoom buttons sit on it, outside
          the picture (role="img" hides what is inside it from screen readers) */}
      <div className="relative w-full min-w-0 rounded-lg border border-border bg-muted">
        <div ref={box} className="w-full min-w-0" role="img" aria-label={describeGraph(data, centerLabel)}>
          <EChart option={option} height={tall} onReady={onReady} onWidth={setWidth} onClick={onClick} />
        </div>
        <div className="absolute top-2 right-2 z-10 flex flex-col gap-1">
          <Button type="button" variant="outline" size="icon-sm" aria-label="Zoom in" title="Zoom in" onClick={() => zoomBy(ZOOM_STEP)}>
            <ZoomIn aria-hidden="true" />
          </Button>
          <Button type="button" variant="outline" size="icon-sm" aria-label="Zoom out" title="Zoom out" onClick={() => zoomBy(1 / ZOOM_STEP)}>
            <ZoomOut aria-hidden="true" />
          </Button>
          <Button type="button" variant="outline" size="icon-sm" aria-label="Reset the view" title="The whole tree in the box again" onClick={fit}>
            <RotateCcw aria-hidden="true" />
          </Button>
        </div>
      </div>
      {saveError && (
        <div className="mt-2 rounded-lg border border-destructive/20 bg-danger-soft px-3 py-2 text-[12.5px] text-destructive" role="alert">{saveError}</div>
      )}
      <div className="mt-2 text-xs leading-relaxed text-muted-foreground">
        {selectedLabel ? `${fullStop(`Selected: ${selectedLabel}`)} ` : ''}Drag to move, scroll on the graph or pinch to zoom; Fit shows it all again.
      </div>
    </Card>
  )
}
