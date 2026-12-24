// 22-Dec: the failure forecast chart of the Machines flow of Machine Maintenance (loaded lazily with ECharts): the option
// comes from maintenanceForecastOption.ts, given the theme's colours and whether the box is narrow (a phone).
// Screen readers get `label`.
import { useMemo, useState } from 'react'
import type { AskAbout } from '../pageHelpClick'
import type { ChartClick } from './chartAsk'
import { type Colours, NARROW, readColours } from './chartOption'
import EChart from './EChart'
import type { EChartsCoreOption } from './echarts'
import './echartsMaintenance'
import useThemeName from './useThemeName'
import './chart.css'

export interface ForecastChartProps {
  make: (colours: Colours, narrow: boolean) => EChartsCoreOption
  label: string
  name: string // data-forecast-chart
  height?: number
  onAsk?: (click: ChartClick) => AskAbout | null // 24-Dec: a click on a point, for the page assistant
}

export default function MaintenanceForecastChart({ make, label, name, height = 220, onAsk }: ForecastChartProps) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const option = useMemo(() => make(colours, narrow), [make, colours, narrow])
  return (
    <div className="relative w-full min-w-0" role="img" aria-label={label} data-forecast-chart={name}>
      <EChart option={option} height={narrow ? Math.min(height, 200) : height} onWidth={setWidth} onAsk={onAsk} />
    </div>
  )
}
