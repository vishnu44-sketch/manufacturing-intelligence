// 22-Dec: one chart of the Product Lifecycle page's machine and quality popups (loaded lazily with ECharts, like
// LifecycleChart.tsx): a click on a bar, Pareto bar, donut slice or reading point gives its drill key to onPick (the
// popup's drill down); the colours follow the theme (light / dark); screen readers get a sentence instead of the picture.
import { useMemo, useState } from 'react'
import type { InsightChart } from '../lifecycleInsightTypes'
import { NARROW, readColours } from './chartOption'
import EChart from './EChart'
import './echartsInsight'
import { insightChartLabel, insightClickKey, insightOption } from './lifecycleInsightOption'
import useThemeName from './useThemeName'
import './chart.css'

export default function LifecycleInsightChart({ chart, height = 220, onPick }: { chart: InsightChart; height?: number; onPick?: (key: string) => void }) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const option = useMemo(() => insightOption(chart, colours, narrow), [chart, colours, narrow])
  return (
    <div className="relative w-full min-w-0" role="img" aria-label={insightChartLabel(chart)} data-insight-chart={chart.key} data-insight-type={chart.type}>
      <EChart option={option} height={height} onWidth={setWidth}
        onClick={(params) => { const key = insightClickKey(chart, params); if (key) onPick?.(key) }} />
    </div>
  )
}
