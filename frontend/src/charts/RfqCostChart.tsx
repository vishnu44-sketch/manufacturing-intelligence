// 22-Dec: one chart of the RFQ cost estimate popup (loaded lazily with ECharts, like LifecycleChart.tsx): a bar's click
// gives its category's key to onPick (the popup's drill down / through); the colours follow the theme (light / dark);
// screen readers get a sentence instead of the picture.
import { useMemo, useState } from 'react'
import type { RfqCostChart as Chart } from '../rfqCostTypes'
import { NARROW, readColours } from './chartOption'
import { rfqCostAsk } from './chartAsk'
import EChart from './EChart'
import './echartsRfqCost'
import { rfqCostChartLabel, rfqCostClickKey, rfqCostOption } from './rfqCostOption'
import useThemeName from './useThemeName'
import './chart.css'

export default function RfqCostChart({ chart, height = 220, onPick }: { chart: Chart; height?: number; onPick?: (key: string) => void }) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const option = useMemo(() => rfqCostOption(chart, colours, narrow), [chart, colours, narrow])
  return (
    <div className="relative w-full min-w-0" role="img" aria-label={rfqCostChartLabel(chart)} data-rfq-cost-chart={chart.key}>
      <EChart option={option} height={height} onWidth={setWidth} onAsk={(click) => rfqCostAsk(chart, click)}
        onClick={(params) => { const key = rfqCostClickKey(chart, params); if (key) onPick?.(key) }} />
    </div>
  )
}
