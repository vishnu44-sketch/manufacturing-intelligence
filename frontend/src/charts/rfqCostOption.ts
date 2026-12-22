// 22-Dec: the ECharts options of the RFQ cost estimate popup (pure, no React): the bars reuse the Lifecycle popup's
// bar builder (lifecycleOption.ts: grouped / stacked, vertical / horizontal, the app's palette, short Indian numbers on
// the axis, the full value in the tooltip); the cost heads are a donut (material first, then each operation) with the
// total in the middle. rfqCostChartLabel is the sentence screen readers get instead of the picture.
import type { LifecycleBasis } from '../lifecycleTypes'
import type { RfqCostChart } from '../rfqCostTypes'
import { type Colours, FONT, escapeHtml, shortValue } from './chartOption'
import type { EChartsCoreOption } from './echarts'
import { chartValueText, lifecycleOption } from './lifecycleOption'

/** The option of one popup chart. */
export function rfqCostOption(chart: RfqCostChart, colours: Colours, narrow = false): EChartsCoreOption {
  if (chart.type === 'bars') {
    return lifecycleOption({
      type: 'bars', title: chart.title, unit: chart.unit, basis: (chart.basis === 'mixed' ? 'estimated' : chart.basis) as LifecycleBasis,
      categories: chart.categories, series: chart.series, horizontal: chart.horizontal, stacked: chart.stacked,
    }, colours, narrow)
  }
  const colour = (i: number) => colours.series[i % colours.series.length] ?? colours.series[0]
  const total = chart.total ?? chart.slices.reduce((s, x) => s + (x.value || 0), 0)
  return {
    animation: false,
    color: chart.slices.map((_, i) => colour(i)),
    tooltip: {
      trigger: 'item', confine: true, backgroundColor: colours.surface, borderColor: colours.line,
      textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 12 },
      formatter: (p: { name: string; value: number; percent: number }) =>
        `<b>${escapeHtml(p.name)}</b><br/>${escapeHtml(chartValueText(p.value, chart.unit))} (${p.percent.toLocaleString('en-IN', { maximumFractionDigits: 1 })} %)`,
    },
    legend: {
      type: 'scroll', orient: narrow ? 'horizontal' : 'vertical', right: narrow ? undefined : 0, bottom: narrow ? 0 : undefined,
      top: narrow ? undefined : 'middle', icon: 'circle', itemWidth: 8, itemHeight: 8,
      textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 11 },
    },
    title: {
      text: `INR ${shortValue(total)}`, subtext: 'total', left: narrow ? 'center' : '34%', top: 'center', textAlign: 'center',
      textStyle: { color: colours.head, fontFamily: FONT, fontSize: 14, fontWeight: 600 },
      subtextStyle: { color: colours.muted, fontFamily: FONT, fontSize: 10.5 },
    },
    series: [{
      type: 'pie', radius: ['48%', '74%'], center: [narrow ? '50%' : '35%', '50%'], avoidLabelOverlap: true,
      itemStyle: { borderColor: colours.surface, borderWidth: 2, borderRadius: 4 },
      label: { show: false }, labelLine: { show: false },
      data: chart.slices.map((s) => ({ name: s.label, value: s.value })),
    }],
  }
}

/** The chart in one sentence (screen readers). */
export function rfqCostChartLabel(chart: RfqCostChart): string {
  if (chart.type === 'donut') {
    return `${chart.title}: ${chart.slices.map((s) => `${s.label} ${chartValueText(s.value, chart.unit)}`).join('; ')}.`
  }
  const parts: string[] = []
  for (const s of chart.series) {
    chart.categories.forEach((c, i) => parts.push(`${chart.series.length > 1 ? `${s.name} ` : ''}${c} ${chartValueText(s.values[i], chart.unit)}`))
  }
  return `${chart.title}: ${parts.slice(0, 20).join('; ')}.`
}

/** The click target of a chart's bar (its category's key), or '' (a donut slice is not a drill). */
export function rfqCostClickKey(chart: RfqCostChart, params: unknown): string {
  if (chart.type !== 'bars') return ''
  const index = (params as { dataIndex?: number } | null)?.dataIndex
  return typeof index === 'number' ? chart.keys[index] ?? '' : ''
}
