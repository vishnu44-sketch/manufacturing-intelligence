// 22-Dec: the ECharts options of the customer ML popups on the Product Lifecycle page (pure, no React):
//   bars / trend  the Lifecycle popup's own builders (lifecycleOption.ts: the forecast dashed, its 80 % band soft);
//   scatter       bubbles (x, y, size) - a segment's customers by the model's features, rules by support / confidence;
//   heatmap       customer x product expected units (the future buyers' matrix);
//   network       products as nodes, cross-sell rules as arrows (width = lift), a circular layout (no physics).
// customerMlTarget turns an ECharts click into the popup's drill values (a bar, a bubble, a matrix row, an arrow).
// The colours come from readColours (light / dark), never written here; the screen-reader sentence is
// customerMlChartLabel.
import type { CustomerMlChart, CustomerMlParams } from '../customerMlTypes'
import type { LifecycleChart } from '../lifecycleTypes'
import { type Colours, FONT, escapeHtml, fade, shortValue } from './chartOption'
import type { EChartsCoreOption } from './echarts'
import { chartValueText, lifecycleOption } from './lifecycleOption'

const text = (colours: Colours) => ({ color: colours.muted, fontFamily: FONT, fontSize: 11 })

function tip(colours: Colours) {
  return {
    trigger: 'item', confine: true, backgroundColor: colours.surface, borderColor: colours.line,
    textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 12 },
  }
}

const axisLabel = (colours: Colours, unit: string) =>
  ({ ...text(colours), formatter: (v: number) => (unit === 'pct' ? `${shortValue(v)}%` : shortValue(v)) })

/** The Lifecycle chart shape of a bars / trend chart (the same look as the stage popup's chart). */
export function asLifecycleChart(chart: CustomerMlChart): Exclude<LifecycleChart, { type: 'missing' }> | null {
  if (chart.type === 'bars') {
    return { type: 'bars', title: chart.title, unit: chart.unit, basis: chart.basis, categories: chart.categories,
      series: chart.series, horizontal: chart.horizontal, stacked: false }
  }
  if (chart.type === 'trend') {
    return { type: 'trend', title: chart.title, unit: chart.unit, basis: chart.basis, categories: chart.categories,
      series: chart.series, band: chart.band ? { name: '80 % range', ...chart.band } : null }
  }
  return null
}

/** The ECharts option of one popup chart. */
export function customerMlOption(chart: CustomerMlChart, colours: Colours, narrow = false): EChartsCoreOption {
  if (chart.type === 'bars' || chart.type === 'trend') return lifecycleOption(asLifecycleChart(chart)!, colours, narrow)
  const colour = (i: number) => colours.series[i % colours.series.length] ?? colours.series[0]

  if (chart.type === 'scatter') {
    const groups = [...new Set(chart.points.map((p) => p.group))]
    const sizes = chart.points.map((p) => Math.abs(p.size ?? 0))
    const biggest = Math.max(1, ...sizes)
    return {
      animation: false,
      grid: { top: groups.length > 1 ? 30 : 12, right: 16, bottom: 28, left: 8, containLabel: true },
      legend: groups.length > 1 ? { top: 0, left: 0, icon: 'circle', itemWidth: 8, itemHeight: 8, textStyle: { color: colours.ink, fontFamily: FONT, fontSize: 11.5 } } : undefined,
      tooltip: {
        ...tip(colours),
        formatter: (p: { data: { tip: string } }) => p.data.tip,
      },
      xAxis: { type: 'value', name: chart.x.label, nameLocation: 'middle', nameGap: 22, nameTextStyle: text(colours), axisLabel: axisLabel(colours, chart.x.unit), splitLine: { lineStyle: { color: colours.line, type: 'dashed' } }, scale: true },
      yAxis: { type: 'value', name: chart.y.label, nameTextStyle: text(colours), axisLabel: axisLabel(colours, chart.y.unit), splitLine: { lineStyle: { color: colours.line, type: 'dashed' } }, scale: true },
      series: groups.map((g, gi) => ({
        type: 'scatter', name: g,
        data: chart.points.map((p, i) => ({ p, i })).filter(({ p }) => p.group === g && p.x != null && p.y != null).map(({ p, i }) => ({
          value: [p.x, p.y], index: i,
          symbolSize: 8 + 30 * Math.sqrt(Math.abs(p.size ?? 0) / biggest),
          tip: `<b>${escapeHtml(p.label)}</b><br/>${escapeHtml(chart.x.label)}: <b>${escapeHtml(chartValueText(p.x, chart.x.unit))}</b>`
            + `<br/>${escapeHtml(chart.y.label)}: <b>${escapeHtml(chartValueText(p.y, chart.y.unit))}</b>`
            + (p.size != null ? `<br/>Size: <b>${escapeHtml(shortValue(p.size))}</b>` : ''),
        })),
        itemStyle: { color: fade(colour(gi), 0.62), borderColor: colour(gi), borderWidth: 1 },
        emphasis: { focus: 'series' },
      })),
    }
  }

  if (chart.type === 'heatmap') {
    const values = chart.cells.map((c) => c[2])
    return {
      animation: false,
      grid: { top: 8, right: 10, bottom: 56, left: 8, containLabel: true },
      tooltip: {
        ...tip(colours),
        formatter: (p: { data: [number, number, number] }) => `<b>${escapeHtml(chart.rows[p.data[1]] ?? '')}</b><br/>`
          + `${escapeHtml(chart.cols[p.data[0]] ?? '')}: <b>${escapeHtml(chartValueText(p.data[2], chart.unit))}</b>`,
      },
      xAxis: { type: 'category', data: chart.cols, axisLabel: { ...text(colours), rotate: narrow ? 60 : 30, interval: 0 }, splitArea: { show: true } },
      yAxis: { type: 'category', data: chart.rows, inverse: true, axisLabel: { ...text(colours), width: narrow ? 80 : 150, overflow: 'truncate' }, splitArea: { show: true } },
      visualMap: {
        min: 0, max: Math.max(1, ...values), calculable: false, orient: 'horizontal', left: 'center', bottom: 0,
        itemWidth: 10, itemHeight: 90, textStyle: text(colours), inRange: { color: [fade(colour(0), 0.12), colour(0)] },
      },
      series: [{
        type: 'heatmap', data: chart.cells,
        label: { show: !narrow, color: colours.ink, fontFamily: FONT, fontSize: 10.5, formatter: (p: { data: number[] }) => shortValue(p.data[2]) },
        itemStyle: { borderColor: colours.surface, borderWidth: 1 },
      }],
    }
  }

  // network: a circular layout, arrows A -> B
  const most = Math.max(1, ...chart.links.map((l) => l.lift ?? 0))
  return {
    animation: false,
    tooltip: {
      ...tip(colours),
      formatter: (p: { dataType: string; data: { tip?: string } }) => p.data?.tip ?? '',
    },
    series: [{
      type: 'graph', layout: 'circular', circular: { rotateLabel: true }, roam: false, top: 30, bottom: 30, left: 40, right: 40,
      edgeSymbol: ['none', 'arrow'], edgeSymbolSize: 7,
      label: { show: true, position: 'right', color: colours.ink, fontFamily: FONT, fontSize: 10.5, formatter: (p: { data: { id: string } }) => p.data.id },
      data: chart.nodes.map((n) => ({
        id: n.id, name: n.id, symbolSize: 10 + 4 * Math.min(6, n.rules),
        itemStyle: { color: colour(0), borderColor: colours.surface, borderWidth: 1 },
        tip: `<b>${escapeHtml(n.label)}</b><br/>${n.rules} rule${n.rules === 1 ? '' : 's'}`,
      })),
      links: chart.links.map((l) => ({
        source: l.source, target: l.target,
        lineStyle: { width: 1 + 4 * Math.sqrt((l.lift ?? 0) / most), color: colour(1), opacity: 0.7, curveness: 0.15 },
        tip: `<b>${escapeHtml(l.source)} → ${escapeHtml(l.target)}</b><br/>Lift <b>${escapeHtml(chartValueText(l.lift, 'qty'))}</b>`
          + `, confidence <b>${escapeHtml(chartValueText(l.confidence, 'pct'))}</b>`,
      })),
      emphasis: { focus: 'adjacency' },
    }],
  }
}

/** The drill values of a click on a chart (null: nothing to open). */
export function customerMlTarget(chart: CustomerMlChart, params: unknown): CustomerMlParams | null {
  const p = (params ?? {}) as { dataIndex?: number; dataType?: string; data?: { index?: number } | number[]; componentType?: string }
  if (chart.type === 'bars') return typeof p.dataIndex === 'number' ? chart.targets[p.dataIndex] ?? null : null
  if (chart.type === 'scatter') {
    const index = !Array.isArray(p.data) ? p.data?.index : undefined
    return typeof index === 'number' ? chart.points[index]?.params ?? null : null
  }
  if (chart.type === 'heatmap') {
    if (p.componentType === 'yAxis') return null
    const cell = Array.isArray(p.data) ? p.data : null
    return cell ? chart.row_targets[cell[1]] ?? null : null
  }
  if (chart.type === 'network') {
    return p.dataType === 'edge' && typeof p.dataIndex === 'number' ? chart.links[p.dataIndex]?.params ?? null : null
  }
  return null
}

/** Whether a click on the chart opens something (the cursor and the hint). */
export function customerMlClickable(chart: CustomerMlChart): boolean {
  if (chart.type === 'bars') return chart.targets.some(Boolean)
  if (chart.type === 'scatter') return chart.points.some((p) => p.params)
  if (chart.type === 'heatmap') return chart.row_targets.length > 0
  if (chart.type === 'network') return chart.links.length > 0
  return false
}

/** The chart in one sentence (screen readers). */
export function customerMlChartLabel(chart: CustomerMlChart): string {
  let parts: string[] = []
  if (chart.type === 'bars' || chart.type === 'trend') {
    parts = chart.series.flatMap((s) => chart.categories.map((c, i) => [c, s.values[i]] as const)
      .filter(([, v]) => v != null).slice(0, 8).map(([c, v]) => `${chart.series.length > 1 ? `${s.name} ` : ''}${c} ${chartValueText(v, chart.unit)}`))
  } else if (chart.type === 'scatter') {
    parts = chart.points.slice(0, 8).map((p) => `${p.label}: ${chartValueText(p.x, chart.x.unit)}, ${chartValueText(p.y, chart.y.unit)}`)
  } else if (chart.type === 'heatmap') {
    parts = chart.cells.slice(0, 8).map((c) => `${chart.rows[c[1]]} - ${chart.cols[c[0]]} ${chartValueText(c[2], chart.unit)}`)
  } else {
    parts = chart.links.slice(0, 8).map((l) => `${l.source} to ${l.target} lift ${chartValueText(l.lift, 'qty')}`)
  }
  return parts.length ? `${chart.title}: ${parts.join('; ')}.` : `${chart.title}: no values.`
}
