// 22-Dec: one chart of the customer ML popups on the Product Lifecycle page (loaded lazily with ECharts): bars, the
// history vs forecast trend, a bubble scatter, the customer x product heatmap or the cross-sell network
// (customerMlOption.ts). A click on a bar / bubble / matrix row / arrow drills into it (onPick). The colours follow the
// theme (light / dark). Screen readers get a sentence instead of the picture; the list beside the charts is the
// keyboard way to the same drills.
import { useMemo, useState } from 'react'
import type { CustomerMlChart as Chart, CustomerMlParams } from '../customerMlTypes'
import { NARROW, readColours } from './chartOption'
import { customerMlChartLabel, customerMlClickable, customerMlOption, customerMlTarget } from './customerMlOption'
import EChart from './EChart'
import './echartsGraph'
import './echartsLifecycle'
import useThemeName from './useThemeName'
import './chart.css'

export default function CustomerMlChart({ chart, height = 230, onPick }: { chart: Chart; height?: number; onPick?: (params: CustomerMlParams) => void }) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const option = useMemo(() => customerMlOption(chart, colours, narrow), [chart, colours, narrow])
  const clickable = !!onPick && customerMlClickable(chart)
  return (
    <div className={clickable ? 'relative w-full min-w-0 cursor-pointer' : 'relative w-full min-w-0'} role="img"
      aria-label={customerMlChartLabel(chart)} data-customer-ml-chart={chart.key} data-chart-type={chart.type}>
      <EChart option={option} height={height} onWidth={setWidth}
        onClick={(params) => {
          const target = customerMlTarget(chart, params)
          if (target && onPick) onPick(target)
        }} />
    </div>
  )
}
