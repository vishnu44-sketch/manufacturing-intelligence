// 09-Dec: one small chart of a run on the Machine Maintenance page (loaded lazily with ECharts, like the other charts):
// a group of readings over the reading times, with the flagged spans, the event lines and the selected reading
// (maintenanceOption.ts). A click anywhere on the plot (or on a point) selects the reading under it. The colours
// follow the theme (light / dark). Screen readers get a sentence instead of the picture; the reading selector under
// the charts is the keyboard way to move through the readings.
import { useMemo, useRef, useState } from 'react'
import type { MaintenanceEvent, MaintenanceReading } from '../maintenanceTypes'
import { NARROW, readColours } from './chartOption'
import { readingAsk } from './chartAsk'
import EChart from './EChart'
import type { EChartsType } from './echarts'
import './echartsMaintenance'
import { type ReadingChart, readingChartLabel, readingOption } from './maintenanceOption'
import useThemeName from './useThemeName'
import './chart.css'

export interface MaintenanceChartProps {
  chart: ReadingChart
  readings: MaintenanceReading[]
  events: MaintenanceEvent[]
  selected: number
  onPick: (index: number) => void
  height?: number
}

export default function MaintenanceChart({ chart, readings, events, selected, onPick, height }: MaintenanceChartProps) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const option = useMemo(
    () => readingOption({ chart, readings, events, selected, colours, narrow }),
    [chart, readings, events, selected, colours, narrow],
  )
  const pick = useRef({ onPick, count: readings.length })
  pick.current = { onPick, count: readings.length }

  /** A click on the plot, not only on a point: the reading under the mouse (real ECharts only). */
  function ready(made: EChartsType | null) {
    if (!made || typeof made.getZr !== 'function') return
    made.getZr().on('click', (event: { offsetX: number; offsetY: number }) => {
      const at = [event.offsetX, event.offsetY]
      if (!made.containPixel('grid', at)) return
      const [index] = made.convertFromPixel({ seriesIndex: 0 }, at) as number[]
      if (Number.isFinite(index)) pick.current.onPick(Math.max(0, Math.min(pick.current.count - 1, Math.round(index))))
    })
  }

  return (
    <div className="relative w-full min-w-0" role="img" aria-label={readingChartLabel(chart, readings)} data-reading-chart={chart.kind}>
      <EChart option={option} height={height ?? (narrow ? 170 : 190)} onWidth={setWidth} onReady={ready}
        onAsk={(click) => readingAsk(chart, readings, click)}
        onClick={(params) => {
          const index = (params as { dataIndex?: number }).dataIndex
          if (typeof index === 'number') pick.current.onPick(index)
        }} />
    </div>
  )
}
