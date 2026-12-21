// 19-Dec (trace step 3): the drawing of the Knowledge graph's TRACE (loaded lazily with ECharts, like GraphChart). The
// option is charts/traceOption.ts; the places components/traceData.traceLayout. A click on a card selects it (a group
// opens too, "+N more" reads more - GraphTrace decides); a double-click on a record traces from it. Zoom in / out /
// Fit, like the chain's drawing; the box is as tall as the tree needs (full screen: the screen's height).
import { Maximize, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import { useCallback, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import type { TraceLayout } from '../components/traceData'
import { readColours } from './chartOption'
import EChart from './EChart'
import type { EChartsType } from './echarts'
import './echartsGraph'
import { buildTraceOption, traceHeight } from './traceOption'
import useThemeName from './useThemeName'
import './chart.css'

export interface TraceChartProps {
  layout: TraceLayout
  selected: string | null
  title: string
  label: string // what the drawing shows, in words (for a screen reader)
  onSelect: (id: string) => void
  onOpen: (id: string) => void
  height?: number // full screen: the screen's height
}

/** The card id of an ECharts mouse event ('' for a line or the background). */
function cardId(params: unknown): string {
  const p = params as { dataType?: string; data?: { id?: unknown } } | null
  return p && p.dataType === 'node' && typeof p.data?.id === 'string' ? p.data.id : ''
}

export default function TraceChart({ layout, selected, title, label, onSelect, onOpen, height }: TraceChartProps) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const chart = useRef<EChartsType | null>(null)
  const [width, setWidth] = useState(0)
  const [fits, setFits] = useState(0) // Fit: a new option (zoom 1, the whole tree framed)
  const handlers = useRef({ onSelect, onOpen })
  handlers.current = { onSelect, onOpen }
  const tall = height ?? Math.min(1400, traceHeight(layout, width))
  // eslint-disable-next-line react-hooks/exhaustive-deps -- fits: Fit draws the same tree again at its own place
  const option = useMemo(() => buildTraceOption(layout, colours, { width, selected }), [layout, colours, width, selected, fits])

  const onReady = useCallback((made: EChartsType | null) => {
    chart.current = made
    made?.on('dblclick', (params: unknown) => {
      const id = cardId(params)
      if (id) handlers.current.onOpen(id)
    })
  }, [])
  const onClick = useCallback((params: unknown) => {
    const id = cardId(params)
    if (id) handlers.current.onSelect(id)
  }, [])
  const zoomBy = (factor: number) => {
    const made = chart.current
    if (!made) return
    made.dispatchAction({ type: 'graphRoam', seriesIndex: 0, zoom: factor, originX: (made.getWidth?.() || 0) / 2, originY: (made.getHeight?.() || 0) / 2 })
  }

  return (
    <Card className="gap-0 px-4 pt-3 pb-3 max-[700px]:px-2.5">
      <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 text-[13.5px] font-semibold text-heading [overflow-wrap:anywhere]">{title}</div>
        <Button type="button" variant="outline" size="sm" className="ml-auto" onClick={() => setFits((n) => n + 1)} title="The whole trace in the box again">
          <Maximize aria-hidden="true" />Fit
        </Button>
      </div>
      <div className="relative w-full min-w-0 rounded-lg border border-border bg-muted">
        <div className="w-full min-w-0" role="img" aria-label={label}>
          <EChart option={option} height={tall} onReady={onReady} onWidth={setWidth} onClick={onClick} />
        </div>
        <div className="absolute top-2 right-2 z-10 flex flex-col gap-1">
          <Button type="button" variant="outline" size="icon-sm" aria-label="Zoom in" title="Zoom in" onClick={() => zoomBy(1.25)}>
            <ZoomIn aria-hidden="true" />
          </Button>
          <Button type="button" variant="outline" size="icon-sm" aria-label="Zoom out" title="Zoom out" onClick={() => zoomBy(0.8)}>
            <ZoomOut aria-hidden="true" />
          </Button>
          <Button type="button" variant="outline" size="icon-sm" aria-label="Reset the view" title="The whole trace in the box again" onClick={() => setFits((n) => n + 1)}>
            <RotateCcw aria-hidden="true" />
          </Button>
        </div>
      </div>
      <div className="mt-2 text-xs leading-relaxed text-muted-foreground">
        Click a card for its details; a group (&quot;84 pumps&quot;) opens under its card, &quot;+N more&quot; reads more of it.
        Double-click a record to trace from it. Drag to move; scroll on the graph or use + and − to zoom.
      </div>
    </Card>
  )
}
