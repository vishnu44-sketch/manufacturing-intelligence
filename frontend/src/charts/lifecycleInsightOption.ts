// 22-Dec: the ECharts options of the Product Lifecycle page's machine and quality popups (pure, no React), by chart type:
//   bars / trend  the Lifecycle popup's own builders (lifecycleOption.ts);
//   donut         one slice per part (the failure types that may occur), the total in the middle;
//   pareto        bars biggest first + the cumulative % line on a second axis (0-100 %) with the 80 % line;
//   readings      a line per series over time (2 value axes: readings / %, score), the anomaly / fault markers as
//                 points on the line, the focus alarm's window shaded, the normal value as a dashed line;
//   measures      each measured value against its limits (a low-high bar, the nominal and the value as a dot; red
//                 when out of limits).
// insightClickKey gives the drill key of a click (a bar, a Pareto bar, a donut slice or a reading point).
// insightChartLabel is the sentence screen readers get instead of the picture.
import type { InsightChart } from '../lifecycleInsightTypes'
import { type Colours, FONT, escapeHtml, fade, shortValue } from './chartOption'
import type { EChartsCoreOption } from './echarts'
import { chartValueText, lifecycleOption } from './lifecycleOption'

const axisText = (colours: Colours) => ({ color: colours.muted, fontFamily: FONT, fontSize: 11 })
const tipBox = (colours: Colours) => ({
  confine: true, backgroundColor: colours.surface, borderColor: colours.line,
  textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 12 },
})
const legendOf = (colours: Colours) =>
  ({ type: 'scroll', top: 0, left: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 11.5 } })
const valueAxis = (colours: Colours, unit: string, extra: Record<string, unknown> = {}) => ({
  type: 'value',
  axisLabel: { ...axisText(colours), formatter: (v: number) => (unit === 'pct' ? `${shortValue(v)}%` : shortValue(v)) },
  splitLine: { lineStyle: { color: colours.line, type: 'dashed' } },
  axisLine: { show: false }, axisTick: { show: false }, ...extra,
})
const categoryAxis = (colours: Colours, data: string[], narrow: boolean) => ({
  type: 'category', data,
  axisLabel: { ...axisText(colours), hideOverlap: true, width: narrow ? 70 : 120, overflow: 'truncate' },
  axisLine: { lineStyle: { color: colours.line } }, axisTick: { show: false },
})

const MARK_COLOUR = (colours: Colours, level: string) => (level === 'alarm' ? colours.down : level === 'flag' ? colours.series[2] : colours.series[3])

/** The option of one popup chart. */
export function insightOption(chart: InsightChart, colours: Colours, narrow = false): EChartsCoreOption {
  const colour = (i: number) => colours.series[i % colours.series.length] ?? colours.series[0]
  if (chart.type === 'bars') {
    return lifecycleOption({
      type: 'bars', title: chart.title, unit: chart.unit, basis: chart.basis, categories: chart.categories,
      series: chart.series.map((s) => ({ ...s, values: s.values })), horizontal: chart.horizontal, stacked: chart.stacked,
    }, colours, narrow)
  }
  if (chart.type === 'trend') {
    return lifecycleOption({
      type: 'trend', title: chart.title, unit: chart.unit, basis: chart.basis, categories: chart.categories,
      series: chart.series, band: null,
    }, colours, narrow)
  }
  if (chart.type === 'donut') {
    const total = chart.parts.reduce((s, p) => s + (p.value || 0), 0)
    return {
      animation: false,
      color: chart.parts.map((_, i) => colour(i)),
      tooltip: {
        trigger: 'item', ...tipBox(colours),
        formatter: (p: { name: string; value: number; percent: number }) =>
          `<b>${escapeHtml(p.name)}</b><br/>${escapeHtml(chartValueText(p.value, chart.unit))} (${p.percent.toLocaleString('en-IN', { maximumFractionDigits: 1 })} %)`,
      },
      legend: {
        type: 'scroll', orient: narrow ? 'horizontal' : 'vertical', right: narrow ? undefined : 0, bottom: narrow ? 0 : undefined,
        top: narrow ? undefined : 'middle', icon: 'circle', itemWidth: 8, itemHeight: 8,
        textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 11 },
      },
      title: {
        text: shortValue(total), subtext: 'readings', left: narrow ? 'center' : '34%', top: 'center', textAlign: 'center',
        textStyle: { color: colours.head, fontFamily: FONT, fontSize: 14, fontWeight: 600 },
        subtextStyle: { color: colours.muted, fontFamily: FONT, fontSize: 10.5 },
      },
      series: [{
        type: 'pie', radius: ['48%', '74%'], center: [narrow ? '50%' : '35%', '50%'], avoidLabelOverlap: true,
        itemStyle: { borderColor: colours.surface, borderWidth: 2, borderRadius: 4 },
        label: { show: false }, labelLine: { show: false },
        data: chart.parts.map((p) => ({ name: p.label, value: p.value })),
      }],
    }
  }
  if (chart.type === 'pareto') {
    return {
      animation: false,
      grid: { top: 30, right: 8, bottom: 4, left: 4, containLabel: true },
      tooltip: {
        trigger: 'axis', ...tipBox(colours), axisPointer: { type: 'shadow' },
        formatter: (params: unknown) => {
          const list = (Array.isArray(params) ? params : [params]) as { name: string; seriesName: string; value: number | null; dataIndex: number }[]
          if (!list.length) return ''
          const i = list[0].dataIndex
          return `<b>${escapeHtml(String(list[0].name))}</b><br/>${escapeHtml(chartValueText(chart.values[i], chart.unit))}`
            + `<br/>Cumulative: ${escapeHtml(chartValueText(chart.cumulative[i], 'pct'))}${chart.drill ? '<br/><i>Click to drill down</i>' : ''}`
        },
      },
      legend: { ...legendOf(colours), data: ['Count', 'Cumulative %'] },
      xAxis: categoryAxis(colours, chart.categories, narrow),
      yAxis: [valueAxis(colours, chart.unit), valueAxis(colours, 'pct', { min: 0, max: 100, splitLine: { show: false } })],
      series: [
        {
          type: 'bar', name: 'Count', data: chart.values, barMaxWidth: 26, cursor: chart.drill ? 'pointer' : 'default',
          itemStyle: { color: colour(0), borderRadius: [4, 4, 0, 0] },
        },
        {
          type: 'line', name: 'Cumulative %', yAxisIndex: 1, data: chart.cumulative, symbol: 'circle', symbolSize: 6,
          lineStyle: { width: 2, color: colour(2) }, itemStyle: { color: colour(2), borderColor: colours.surface, borderWidth: 1 },
          markLine: {
            silent: true, symbol: 'none', label: { formatter: '80 %', color: colours.muted, fontSize: 10 },
            lineStyle: { color: colours.muted, type: 'dashed' }, data: [{ yAxis: 80 }],
          },
        },
      ],
    }
  }
  if (chart.type === 'readings') {
    const twoAxes = chart.series.some((s) => s.axis === 1)
    const lines = chart.series.map((s, i) => {
      const c = colour(i)
      const marks = i === 0 ? chart.markers.filter((m) => m.index >= 0 && m.index < chart.times.length) : []
      return {
        type: 'line', name: s.name, data: s.values, yAxisIndex: twoAxes ? (s.axis ?? 0) : 0, connectNulls: false,
        symbol: 'circle', symbolSize: 5, showSymbol: chart.times.length <= 40, cursor: chart.drill ? 'pointer' : 'default',
        lineStyle: { width: 2, color: c, type: s.dashed || s.basis === 'predicted' && i > 0 ? 'dashed' : 'solid' },
        itemStyle: { color: c },
        markPoint: marks.length ? {
          symbol: 'circle', symbolSize: 11, label: { show: false },
          data: marks.map((m) => ({ coord: [m.index, s.values[m.index] ?? 0], name: m.label, itemStyle: { color: MARK_COLOUR(colours, m.level), borderColor: colours.surface, borderWidth: 1.5 } })),
        } : undefined,
        markArea: i === 0 && chart.window ? {
          silent: true, itemStyle: { color: fade(colours.down, 0.12) },
          data: [[{ xAxis: chart.window.from, name: 'Anomaly' }, { xAxis: chart.window.to }]],
          label: { color: colours.down, fontSize: 10.5 },
        } : undefined,
        markLine: i === 0 && chart.normal != null ? {
          silent: true, symbol: 'none', label: { formatter: 'normal', color: colours.muted, fontSize: 10 },
          lineStyle: { color: colours.muted, type: 'dashed' }, data: [{ yAxis: chart.normal }],
        } : undefined,
        z: 3,
      }
    })
    const unitOf = (axis: number) => chart.series.find((s) => (s.axis ?? 0) === axis)?.unit ?? chart.unit
    return {
      animation: false,
      grid: { top: 34, right: 8, bottom: 4, left: 4, containLabel: true },
      tooltip: {
        trigger: 'axis', ...tipBox(colours), axisPointer: { type: 'line', lineStyle: { color: colours.line } },
        formatter: (params: unknown) => {
          const list = (Array.isArray(params) ? params : [params]) as { name: string; seriesName: string; value: number | null; color: string; dataIndex: number; seriesIndex: number }[]
          if (!list.length) return ''
          const i = list[0].dataIndex
          const marks = chart.markers.filter((m) => m.index === i).map((m) => `<span style="color:${MARK_COLOUR(colours, m.level)}">&#9679;</span> ${escapeHtml(m.label)}`)
          return [`<b>${escapeHtml(String(list[0].name))}</b>`, ...list.map((p) => {
            const s = chart.series[p.seriesIndex]
            return `${escapeHtml(p.seriesName)}: <b>${escapeHtml(chartValueText(p.value, s?.unit ?? chart.unit))}</b>`
          }), ...marks].join('<br/>')
        },
      },
      legend: legendOf(colours),
      xAxis: { ...categoryAxis(colours, chart.times, narrow), boundaryGap: false },
      yAxis: twoAxes
        ? [valueAxis(colours, unitOf(0), { scale: true }), valueAxis(colours, unitOf(1), { scale: true, splitLine: { show: false } })]
        : valueAxis(colours, unitOf(0), { scale: true }),
      dataZoom: chart.times.length > 60 ? [{ type: 'inside' }] : undefined,
      series: lines,
    }
  }
  // measures: a low-high range bar (stacked on an invisible base), the value as a dot; red when out of limits
  const points = chart.points
  const low = points.map((p) => p.low)
  const span = points.map((p) => (p.low != null && p.high != null ? p.high - p.low : null))
  return {
    animation: false,
    grid: { top: 30, right: 12, bottom: 4, left: 4, containLabel: true },
    tooltip: {
      trigger: 'axis', ...tipBox(colours), axisPointer: { type: 'shadow' },
      formatter: (params: unknown) => {
        const list = (Array.isArray(params) ? params : [params]) as { dataIndex: number }[]
        const p = points[list[0]?.dataIndex ?? 0]
        if (!p) return ''
        const u = p.unit ? ` ${p.unit}` : ''
        return `<b>${escapeHtml(p.label)}</b><br/>Measured: <b>${p.value ?? '-'}${escapeHtml(u)}</b> (${escapeHtml(p.result ?? '-')})`
          + `<br/>Limits: ${p.low ?? '-'} to ${p.high ?? '-'}${escapeHtml(u)}<br/>Nominal: ${p.nominal ?? '-'}${escapeHtml(u)}`
      },
    },
    legend: { ...legendOf(colours), data: ['Allowed range', 'Measured'] },
    xAxis: valueAxis(colours, 'count', { scale: true }),
    yAxis: { ...categoryAxis(colours, points.map((p) => p.label), narrow), inverse: true },
    series: [
      { type: 'bar', name: '\u200bbase', stack: 'range', data: low, itemStyle: { color: 'transparent' }, silent: true, barMaxWidth: 14 },
      { type: 'bar', name: 'Allowed range', stack: 'range', data: span, itemStyle: { color: fade(colour(1), 0.35), borderRadius: 3 }, barMaxWidth: 14 },
      {
        type: 'scatter', name: 'Measured', symbolSize: 11,
        data: points.map((p, i) => ({ value: [p.value, i], itemStyle: { color: p.result === 'Fail' ? colours.down : colour(0), borderColor: colours.surface, borderWidth: 1.5 } })),
        z: 4,
      },
    ],
  }
}

/** The drill key of a click on a chart, or '' (no drill there). */
export function insightClickKey(chart: InsightChart, params: unknown): string {
  const p = (params ?? {}) as { dataIndex?: number; name?: string; componentType?: string }
  if (p.componentType && p.componentType !== 'series') return ''
  const i = typeof p.dataIndex === 'number' ? p.dataIndex : -1
  if (chart.type === 'bars' || chart.type === 'pareto') return chart.drill && i >= 0 ? chart.keys[i] ?? '' : ''
  if (chart.type === 'donut') return chart.drill && i >= 0 ? chart.parts[i]?.key ?? '' : ''
  if (chart.type === 'readings') return chart.drill && chart.keys && i >= 0 ? chart.keys[i] ?? '' : ''
  return ''
}

/** The chart in one sentence (screen readers). */
export function insightChartLabel(chart: InsightChart): string {
  const join = (parts: string[]) => `${chart.title}: ${parts.slice(0, 20).join('; ') || 'no values'}.`
  switch (chart.type) {
    case 'donut': return join(chart.parts.map((p) => `${p.label} ${chartValueText(p.value, chart.unit)}`))
    case 'pareto': return join(chart.categories.map((c, i) => `${c} ${chartValueText(chart.values[i], chart.unit)} (cumulative ${chartValueText(chart.cumulative[i], 'pct')})`))
    case 'readings': return join([
      `${chart.times.length} points from ${chart.times[0] ?? '-'} to ${chart.times[chart.times.length - 1] ?? '-'}`,
      ...chart.series.map((s) => s.name), ...(chart.markers.length ? [`${chart.markers.length} marked points`] : []),
    ])
    case 'measures': return join(chart.points.map((p) => `${p.label} ${p.value ?? '-'} (${p.result ?? '-'})`))
    default: {
      const parts: string[] = []
      for (const s of chart.series) chart.categories.forEach((c, i) => parts.push(`${chart.series.length > 1 ? `${s.name} ` : ''}${c} ${chartValueText(s.values[i], chart.unit)}`))
      return join(parts)
    }
  }
}
