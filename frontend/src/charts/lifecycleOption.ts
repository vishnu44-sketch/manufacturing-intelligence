// 19-Dec: the ECharts options of the Product Lifecycle popup's ONE primary chart (pure, no React), by the chart type
// of /api/lifecycle/v2/stage:
//   bars        grouped or stacked bars per month / category (vertical or horizontal);
//   trend       a 2px line per series - a predicted series (the ML forecast) dashed, its 80 % band a soft area;
//   funnel      the steps as horizontal bars, biggest first in the flow's order (Required -> Ordered -> Received ->
//               Accepted; Released -> Allocated -> Packed -> Dispatched); the losses are listed beside the chart;
//   flow        a Sankey: good output in the brand colour, scrap red and rework amber branching away;
//   composition one horizontal bar per cost part (the total, price and margin are written beside the chart);
//   missing     no chart (the popup shows the missing fields).
// The series take the app's fixed palette in order (chartOption.ts, light and dark); status colours only for scrap /
// rework. One value axis, recessive axes, short Indian numbers on the axis, the full value in the tooltip.
// lifecycleChartLabel is the sentence screen readers get instead of the picture.
import type { LifecycleChart } from '../lifecycleTypes'
import { type Colours, FONT, escapeHtml, fade, shortValue } from './chartOption'
import type { EChartsCoreOption } from './echarts'

export type DrawnChart = Exclude<LifecycleChart, { type: 'missing' }>

const UNIT_WORD: Record<string, string> = { pct: '%', inr: 'INR', days: 'days', hours: 'h', months: 'months', count: '', qty: '' }

/** A value with its unit for the tooltip. */
export function chartValueText(value: number | null | undefined, unit: string): string {
  if (value == null || !Number.isFinite(value)) return 'No verified data'
  const text = value.toLocaleString('en-IN', { maximumFractionDigits: 2 })
  if (unit === 'pct') return `${text} %`
  if (unit === 'inr') return `INR ${text}`
  const word = UNIT_WORD[unit] ?? unit
  return word ? `${text} ${word}` : text
}

const axisText = (colours: Colours) => ({ color: colours.muted, fontFamily: FONT, fontSize: 11 })

function tooltip(colours: Colours, unit: string, axis: boolean) {
  return {
    trigger: axis ? 'axis' : 'item',
    confine: true,
    backgroundColor: colours.surface,
    borderColor: colours.line,
    textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 12 },
    axisPointer: axis ? { type: 'line', lineStyle: { color: colours.line } } : undefined,
    formatter: (params: unknown) => {
      const list = (Array.isArray(params) ? params : [params]) as
        { name: string; seriesName: string; value: number | null; color: string; data?: { tip?: string } }[]
      if (!list.length) return ''
      if (list[0].data?.tip) return list[0].data.tip
      const head = `<b>${escapeHtml(String(list[0].name))}</b>`
      const lines = list.filter((p) => !p.seriesName.startsWith('\u200b')).map((p) =>
        `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${p.color};margin-right:6px"></span>`
        + `${escapeHtml(p.seriesName)}: <b>${escapeHtml(chartValueText(p.value, unit))}</b>`)
      return [head, ...lines].join('<br/>')
    },
  }
}

function axes(colours: Colours, unit: string, categories: string[], narrow: boolean) {
  const valueAxis = {
    type: 'value',
    minInterval: unit === 'count' ? 1 : undefined, // whole orders, no 0.2 of one
    axisLabel: { ...axisText(colours), formatter: (v: number) => (unit === 'pct' ? `${shortValue(v)}%` : shortValue(v)) },
    splitLine: { lineStyle: { color: colours.line, type: 'dashed' } },
    axisLine: { show: false },
    axisTick: { show: false },
  }
  const categoryAxis = {
    type: 'category',
    data: categories,
    axisLabel: { ...axisText(colours), hideOverlap: true, width: narrow ? 70 : 130, overflow: 'truncate' },
    axisLine: { lineStyle: { color: colours.line } },
    axisTick: { show: false },
  }
  return { valueAxis, categoryAxis }
}

const legendOf = (colours: Colours) =>
  ({ top: 0, left: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 11.5 } })

const BAND = '\u200b' // a band's helper series: no legend entry, no tooltip line

/** The option of the popup's chart. */
export function lifecycleOption(chart: DrawnChart, colours: Colours, narrow = false): EChartsCoreOption {
  const colour = (i: number) => colours.series[i % colours.series.length] ?? colours.series[0]
  const scrap = colours.dark ? '#F87171' : '#DC2626'
  const rework = colours.down

  if (chart.type === 'flow') {
    const known = new Set(chart.nodes.map((n) => n.key))
    const links = chart.links.filter((l) => l.value != null && l.value > 0 && known.has(l.from) && known.has(l.to))
    const used = new Set(links.flatMap((l) => [l.from, l.to]))
    const nodes = chart.nodes.filter((n) => used.has(n.key))
    const label = new Map(nodes.map((n) => [n.key, n.label]))
    return {
      animation: false,
      tooltip: { ...tooltip(colours, chart.unit, false), formatter: undefined },
      series: [{
        type: 'sankey', left: 4, right: narrow ? 60 : 110, top: 8, bottom: 8, nodeGap: 12, nodeWidth: 12, draggable: false,
        emphasis: { focus: 'adjacency' },
        label: { color: colours.ink, fontFamily: FONT, fontSize: 11 },
        itemStyle: { color: colour(0), borderColor: colours.surface, borderWidth: 1 },
        data: nodes.map((n) => ({
          name: n.key, value: n.value ?? undefined,
          label: { formatter: () => n.label },
          tooltip: { formatter: () => `<b>${escapeHtml(n.label)}</b>: ${escapeHtml(chartValueText(n.value, chart.unit))}` },
          itemStyle: { color: /scrap/i.test(n.key) ? scrap : /rework/i.test(n.key) ? rework : colour(0) },
        })),
        links: links.map((l) => ({
          source: l.from, target: l.to, value: l.value,
          lineStyle: { color: l.kind === 'scrap' ? scrap : l.kind === 'rework' ? rework : colour(0), opacity: l.kind === 'good' ? 0.28 : 0.5 },
          tooltip: {
            formatter: () => `${escapeHtml(label.get(l.from) ?? l.from)} → ${escapeHtml(label.get(l.to) ?? l.to)}: `
              + `<b>${escapeHtml(chartValueText(l.value, chart.unit))}</b>${l.kind !== 'good' ? ` (${l.kind})` : ''}`,
          },
        })),
      }],
    }
  }

  if (chart.type === 'funnel' || chart.type === 'composition') {
    const rows = chart.type === 'funnel'
      ? chart.steps.map((s) => ({ label: s.label, value: s.value }))
      : chart.parts.map((p) => ({ label: p.label, value: p.value }))
    const { valueAxis, categoryAxis } = axes(colours, chart.unit, rows.map((r) => r.label), narrow)
    return {
      animation: false,
      grid: { top: 6, right: 56, bottom: 4, left: 4, containLabel: true },
      tooltip: tooltip(colours, chart.unit, false),
      xAxis: valueAxis,
      yAxis: { ...categoryAxis, inverse: true },
      series: [{
        type: 'bar', name: chart.title, data: rows.map((r) => r.value), barMaxWidth: 18,
        itemStyle: { color: colour(0), borderRadius: [0, 4, 4, 0] },
        label: {
          show: true, position: 'right', color: colours.ink, fontFamily: FONT, fontSize: 11,
          formatter: (p: { value: number | null }) => (p.value == null ? '' : chart.unit === 'pct' ? `${shortValue(p.value)}%` : shortValue(p.value)),
        },
      }],
    }
  }

  const { valueAxis, categoryAxis } = axes(colours, chart.unit, chart.categories, narrow)
  const many = chart.series.length > 1

  if (chart.type === 'trend') {
    const lines = chart.series.map((s, i) => {
      const c = colour(i)
      return {
        type: 'line', name: s.name, data: s.values, connectNulls: false, symbol: 'circle', symbolSize: 8, showSymbol: s.values.length <= 14,
        lineStyle: { width: 2, color: c, type: s.dashed || s.basis === 'predicted' ? 'dashed' : 'solid' },
        itemStyle: { color: c, borderColor: colours.surface, borderWidth: 2 },
        z: 3,
      }
    })
    const band = chart.band
      ? [
        { type: 'line', name: `${BAND}low`, data: chart.band.low, stack: 'band', symbol: 'none', lineStyle: { opacity: 0 }, silent: true, z: 1 },
        {
          type: 'line', name: chart.band.name, stack: 'band', symbol: 'none', lineStyle: { opacity: 0 }, silent: true, z: 1,
          data: chart.band.high.map((h, i) => (h == null || chart.band!.low[i] == null ? null : h - (chart.band!.low[i] as number))),
          areaStyle: { color: fade(colour(chart.series.findIndex((s) => s.basis === 'predicted') >= 0 ? chart.series.findIndex((s) => s.basis === 'predicted') : 0), 0.16) },
        },
      ]
      : []
    return {
      animation: false,
      grid: { top: many || band.length ? 30 : 10, right: 14, bottom: 4, left: 4, containLabel: true },
      tooltip: tooltip(colours, chart.unit, true),
      legend: many || band.length ? { ...legendOf(colours), data: [...chart.series.map((s) => s.name), ...(chart.band ? [chart.band.name] : [])] } : undefined,
      xAxis: { ...categoryAxis, boundaryGap: false },
      yAxis: { ...valueAxis, scale: chart.unit !== 'pct' ? false : true },
      series: [...band, ...lines],
    }
  }

  // bars
  const horizontal = chart.horizontal
  const bars = chart.series.map((s, i) => ({
    type: 'bar', name: s.name, data: s.values, stack: chart.stacked ? 'total' : undefined,
    barMaxWidth: horizontal ? 16 : 22, barGap: '20%',
    itemStyle: {
      color: colour(i), borderColor: colours.surface, borderWidth: chart.stacked ? 1 : 0,
      borderRadius: chart.stacked && i < chart.series.length - 1 ? 0 : horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0],
    },
  }))
  return {
    animation: false,
    grid: { top: many ? 30 : 10, right: 12, bottom: 4, left: 4, containLabel: true },
    tooltip: tooltip(colours, chart.unit, !horizontal),
    legend: many ? legendOf(colours) : undefined,
    xAxis: horizontal ? valueAxis : categoryAxis,
    yAxis: horizontal ? { ...categoryAxis, inverse: true } : valueAxis,
    series: bars,
  }
}

/** The chart's values as label / value points (the page assistant's context, the screen-reader sentence). */
export function chartPoints(chart: LifecycleChart, most = 20): { label: string; value: number | null }[] {
  switch (chart.type) {
    case 'missing': return []
    case 'funnel': return chart.steps.slice(0, most).map((s) => ({ label: s.label, value: s.value }))
    case 'composition': return chart.parts.slice(0, most).map((p) => ({ label: p.label, value: p.value }))
    case 'flow': return chart.nodes.slice(0, most).map((n) => ({ label: n.label, value: n.value }))
    default: {
      const out: { label: string; value: number | null }[] = []
      for (const s of chart.series) {
        chart.categories.forEach((c, i) => out.push({ label: chart.series.length > 1 ? `${s.name} ${c}` : c, value: s.values[i] ?? null }))
      }
      return out.slice(-most)
    }
  }
}

/** The chart in one sentence (screen readers). */
export function lifecycleChartLabel(chart: LifecycleChart): string {
  if (chart.type === 'missing') return `${chart.title}: no verified data.`
  const points = chartPoints(chart, 10)
  if (!points.length) return `${chart.title}: no values.`
  return `${chart.title}: ${points.map((p) => `${p.label} ${chartValueText(p.value, chart.unit)}`).join('; ')}.`
}
