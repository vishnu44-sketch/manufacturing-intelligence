// 19-Dec: the Product Lifecycle popup's ONE primary chart (loaded lazily with ECharts, like the other charts): bars,
// a trend with the dashed forecast, a funnel, the production flow (Sankey) or the cost composition
// (lifecycleOption.ts). It fills the height of its box (the popup fits the window); the colours follow the theme
// (light / dark). Screen readers get a sentence instead of the picture.
import { useEffect, useMemo, useRef, useState } from 'react'
import type { LifecycleChart as Chart } from '../lifecycleTypes'
import { NARROW, readColours } from './chartOption'
import { lifecycleAsk } from './chartAsk'
import EChart from './EChart'
import './echartsLifecycle'
import { type DrawnChart, lifecycleChartLabel, lifecycleOption } from './lifecycleOption'
import useThemeName from './useThemeName'
import './chart.css'

export default function LifecycleChart({ chart, fallbackHeight = 240 }: { chart: DrawnChart | Chart; fallbackHeight?: number }) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const drawn = chart.type === 'missing' ? null : chart
  const option = useMemo(() => (drawn ? lifecycleOption(drawn, colours, narrow) : null), [drawn, colours, narrow])
  const box = useRef<HTMLDivElement>(null)
  const [height, setHeight] = useState(fallbackHeight)
  useEffect(() => {
    const el = box.current
    if (!el || typeof ResizeObserver === 'undefined') return // jsdom (the tests)
    const fit = () => { if (el.clientHeight > 0) setHeight(Math.max(160, Math.min(460, el.clientHeight))) }
    fit()
    const watch = new ResizeObserver(fit)
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  return (
    <div ref={box} className="relative h-full min-h-[160px] w-full min-w-0" role="img" aria-label={lifecycleChartLabel(chart)} data-lifecycle-chart={chart.type}>
      {option && <div className="absolute inset-0"><EChart option={option} height={height} onWidth={setWidth}
        onAsk={(click) => lifecycleAsk(chart as Chart, click)} /></div>}
    </div>
  )
}
