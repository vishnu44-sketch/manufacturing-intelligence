// 14-Dec: the ECharts options of the Production page (pure: no React, no ECharts import, so the tests can check them).
// One kind of chart: grouped bars over categories (months, operations, products) - planned against actual, issues
// against receipts - with an optional horizontal layout for long names. Colours come from readColours (light / dark),
// never written here; the series pick a palette index.
import type { EChartsCoreOption } from './echarts'
import { type Colours, FONT, cutText, escapeHtml, shortValue } from './chartOption'

export interface BarSeries {
  name: string
  values: (number | null)[]
  colour: number // index into the theme's series palette
}

export interface BarsInput {
  categories: string[]
  series: BarSeries[]
  unit: 'inr' | 'min' | 'pct' | 'qty'
  colours: Colours
  narrow: boolean
  horizontal?: boolean
}

/** A value as the tooltip and the axis write it. */
export function unitText(value: number | null | undefined, unit: BarsInput['unit'], short = false): string {
  if (value == null || !Number.isFinite(value)) return '-'
  if (unit === 'inr') return short ? shortValue(value) : `INR ${value.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
  if (unit === 'pct') return `${value.toLocaleString('en-IN', { maximumFractionDigits: 1 })}%`
  if (unit === 'min') return `${value.toLocaleString('en-IN', { maximumFractionDigits: 0 })} min`
  return value.toLocaleString('en-IN', { maximumFractionDigits: 1 })
}

export function barsOption({ categories, series, unit, colours, narrow, horizontal = false }: BarsInput): EChartsCoreOption {
  const most = narrow ? 14 : 26
  const categoryAxis = {
    type: 'category', data: categories,
    axisLabel: { color: colours.muted, fontSize: 10.5, hideOverlap: true, formatter: (v: string) => cutText(v, most) },
    axisLine: { lineStyle: { color: colours.line } }, axisTick: { show: false },
  }
  const valueAxis = {
    type: 'value',
    axisLabel: { color: colours.muted, fontSize: 10.5, formatter: (v: number) => unitText(v, unit, true) },
    splitLine: { lineStyle: { color: colours.line } }, axisLine: { show: false }, axisTick: { show: false }, splitNumber: 4,
  }
  return {
    animation: false,
    textStyle: { fontFamily: FONT },
    grid: { left: horizontal ? (narrow ? 96 : 170) : 56, right: 18, top: 34, bottom: horizontal ? 24 : 40, containLabel: false },
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 10, textStyle: { color: colours.ink, fontSize: 11.5 } },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' }, confine: true,
      backgroundColor: colours.surface, borderColor: colours.line, textStyle: { color: colours.ink, fontSize: 12 },
      formatter: (params: { axisValue?: string; seriesName?: string; value?: number | null; marker?: string }[]) => {
        const list = Array.isArray(params) ? params : [params]
        const head = `<div style="font-weight:600;margin-bottom:2px">${escapeHtml(String(list[0]?.axisValue ?? ''))}</div>`
        return head + list.map((p) => `${p.marker ?? ''}${escapeHtml(String(p.seriesName ?? ''))}: <b>${escapeHtml(unitText(p.value ?? null, unit))}</b>`).join('<br/>')
      },
    },
    xAxis: horizontal ? valueAxis : categoryAxis,
    yAxis: horizontal ? { ...categoryAxis, inverse: true } : valueAxis,
    series: series.map((s) => ({
      name: s.name, type: 'bar', data: s.values, barMaxWidth: 22, barGap: '15%',
      itemStyle: { color: colours.series[s.colour % colours.series.length], borderRadius: horizontal ? [0, 3, 3, 0] : [3, 3, 0, 0] },
      emphasis: { focus: 'series' },
    })),
  }
}

/** The sentence a screen reader gets for a chart: each series' total and its biggest category. */
export function barsLabel(title: string, categories: string[], series: BarSeries[], unit: BarsInput['unit']): string {
  const parts = series.map((s) => {
    let best = -1
    s.values.forEach((v, i) => { if (v != null && (best < 0 || v > (s.values[best] ?? -Infinity))) best = i })
    return best < 0 ? `${s.name}: no values` : `${s.name} highest at ${categories[best]} (${unitText(s.values[best], unit)})`
  })
  return `${title}, ${categories.length} ${categories.length === 1 ? 'bar group' : 'bar groups'}: ${parts.join('; ')}.`
}
