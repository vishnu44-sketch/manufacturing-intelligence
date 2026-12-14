// 14-Dec: one bar chart of the Production page (loaded lazily with ECharts, like the other charts): planned against
// actual, issues against receipts (productionOption.ts). The colours follow the theme (light / dark). Screen readers
// get a sentence instead of the picture; the table under each chart has the same numbers.
import { useMemo, useState } from 'react'
import { NARROW, readColours } from './chartOption'
import EChart from './EChart'
import { type BarSeries, type BarsInput, barsLabel, barsOption } from './productionOption'
import useThemeName from './useThemeName'
import './chart.css'

export interface ProductionChartProps {
  title: string
  categories: string[]
  series: BarSeries[]
  unit: BarsInput['unit']
  horizontal?: boolean
  height?: number
}

export default function ProductionChart({ title, categories, series, unit, horizontal, height }: ProductionChartProps) {
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const option = useMemo(
    () => barsOption({ categories, series, unit, colours, narrow, horizontal }),
    [categories, series, unit, colours, narrow, horizontal],
  )
  const tall = height ?? (horizontal ? Math.max(180, 46 + categories.length * (series.length > 1 ? 30 : 22)) : 240)
  return (
    <div className="relative w-full min-w-0" role="img" aria-label={barsLabel(title, categories, series, unit)} data-production-chart={title}>
      <EChart option={option} height={tall} onWidth={setWidth} />
    </div>
  )
}
