// A thin React box around one ECharts chart: init when it appears, setOption when the option changes,
// resize with its box, dispose when it goes. onReady gives the chart (for Download PNG: getDataURL); onClick
// gets ECharts' click (the treemap's drill-down). 24-Dec: onAsk says what a clicked point is about, for the page
// assistant's text box (pageHelpClick.tsx); a click beside the bars / between the points counts for their period.
import { useEffect, useRef } from 'react'
import { type AskAbout, offerAsk } from '../pageHelpClick'
import type { ChartClick } from './chartAsk'
import { type EChartsCoreOption, type EChartsType, init } from './echarts'

export interface EChartProps {
  option: EChartsCoreOption
  height: number
  onReady?: (chart: EChartsType | null) => void
  onWidth?: (width: number) => void // the box's width (a phone draws a smaller chart)
  onClick?: (params: unknown, chart: EChartsType) => void
  onAsk?: (click: ChartClick) => AskAbout | null
}

/** The place on a chart's one category axis under a click on its empty plot; -1: none (a pie, a Sankey, outside). */
function categoryAt(chart: EChartsType, x: number, y: number): number {
  const option = chart.getOption() as { xAxis?: { type?: string }[]; yAxis?: { type?: string }[] }
  const across = option.xAxis?.[0]?.type === 'category'
  if (across === (option.yAxis?.[0]?.type === 'category') || !chart.containPixel('grid', [x, y])) return -1
  const at = chart.convertFromPixel({ gridIndex: 0 }, [x, y]) as number[]
  return Math.round(at[across ? 0 : 1])
}

export default function EChart({ option, height, onReady, onWidth, onClick, onAsk }: EChartProps) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType | null>(null)
  const callbacks = useRef({ onReady, onWidth, onClick, onAsk })
  callbacks.current = { onReady, onWidth, onClick, onAsk }

  useEffect(() => {
    const dom = box.current
    if (!dom) return
    const made = init(dom)
    chart.current = made
    let onPoint = false // this click was on a point: not on the empty plot as well
    made.on('click', (params) => {
      const p = params as unknown as { componentType?: string; seriesIndex?: number; dataIndex?: number; dataType?: string; data?: unknown }
      if (callbacks.current.onAsk && p?.componentType === 'series' && typeof p.dataIndex === 'number') {
        onPoint = true
        offerAsk(callbacks.current.onAsk({ index: p.dataIndex, series: p.seriesIndex ?? 0, dataType: p.dataType, data: p.data }), dom)
      }
      callbacks.current.onClick?.(params, made)
    })
    if (typeof made.getZr === 'function') { // (the tests' stand-in has none)
      made.getZr().on('click', (event: { offsetX: number; offsetY: number }) => {
        const done = onPoint
        onPoint = false
        if (done || !callbacks.current.onAsk) return
        const index = categoryAt(made, event.offsetX, event.offsetY)
        if (index >= 0) offerAsk(callbacks.current.onAsk({ index, series: null }), dom)
      })
    }
    callbacks.current.onReady?.(made)
    callbacks.current.onWidth?.(dom.clientWidth)
    // jsdom (the tests) has no ResizeObserver
    const watch = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => {
      made.resize()
      callbacks.current.onWidth?.(dom.clientWidth)
    })
    watch?.observe(dom)
    return () => {
      watch?.disconnect()
      made.dispose()
      chart.current = null
      callbacks.current.onReady?.(null)
    }
  }, [])

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true }) // the whole option each time (a new kind)
  }, [option])

  useEffect(() => {
    chart.current?.resize()
  }, [height])

  return <div ref={box} className="echart" style={{ width: '100%', height }} />
}
