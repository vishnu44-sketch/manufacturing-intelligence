// 21-Dec: the Data Catalog's lineage flow chart (loaded lazily with ECharts, like TraceChart): Files -> Bronze ->
// Silver -> Gold -> Power BI, the option in lineageOption.ts, the places in components/catalogData.flowLayout. A click on
// a card picks it (the page centres the lineage on it when the catalog can); drag to move, scroll or + / − to zoom.
import { RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import { useCallback, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import type { FlowLayout } from '../components/catalogData'
import { readColours } from './chartOption'
import EChart from './EChart'
import type { EChartsType } from './echarts'
import './echartsGraph'
import { buildLineageOption, lineageHeight } from './lineageOption'
import useThemeName from './useThemeName'
import './chart.css'

export interface LineageChartProps {
  layout: FlowLayout
  selected: string | null
  label: string // what the drawing shows, in words (for a screen reader)
  onSelect: (fqn: string) => void
}

function cardId(params: unknown): string {
  const p = params as { dataType?: string; data?: { id?: unknown } } | null
  const id = p && p.dataType === 'node' && typeof p.data?.id === 'string' ? p.data.id : ''
  return id.startsWith('head:') ? '' : id
}

export default function LineageChart({ layout, selected, label, onSelect }: LineageChartProps) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const chart = useRef<EChartsType | null>(null)
  const [fits, setFits] = useState(0)
  const pick = useRef(onSelect)
  pick.current = onSelect
  // eslint-disable-next-line react-hooks/exhaustive-deps -- fits: Reset draws the same chart again at its own place
  const option = useMemo(() => buildLineageOption(layout, colours, selected), [layout, colours, selected, fits])
  const onReady = useCallback((made: EChartsType | null) => { chart.current = made }, [])
  const onClick = useCallback((params: unknown) => {
    const id = cardId(params)
    if (id) pick.current(id)
  }, [])
  const zoomBy = (factor: number) => {
    const made = chart.current
    if (!made) return
    made.dispatchAction({ type: 'graphRoam', seriesIndex: 0, zoom: factor, originX: (made.getWidth?.() || 0) / 2, originY: (made.getHeight?.() || 0) / 2 })
  }
  return (
    <div className="relative w-full min-w-0 rounded-lg border border-border bg-muted" data-lineage-chart="">
      <div className="w-full min-w-0" role="img" aria-label={label}>
        <EChart option={option} height={lineageHeight(layout)} onReady={onReady} onClick={onClick} />
      </div>
      <div className="absolute top-2 right-2 z-10 flex flex-col gap-1">
        <Button type="button" variant="outline" size="icon-sm" aria-label="Zoom in" title="Zoom in" onClick={() => zoomBy(1.25)}>
          <ZoomIn aria-hidden="true" />
        </Button>
        <Button type="button" variant="outline" size="icon-sm" aria-label="Zoom out" title="Zoom out" onClick={() => zoomBy(0.8)}>
          <ZoomOut aria-hidden="true" />
        </Button>
        <Button type="button" variant="outline" size="icon-sm" aria-label="Reset the view" title="The whole lineage in the box again" onClick={() => setFits((n) => n + 1)}>
          <RotateCcw aria-hidden="true" />
        </Button>
      </div>
    </div>
  )
}
