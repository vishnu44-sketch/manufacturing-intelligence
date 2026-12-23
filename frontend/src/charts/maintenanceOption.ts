// 09-Dec: the ECharts options of the Machine Maintenance page (pure: no React, no ECharts import, so the tests can check
// them). One small line chart per group of readings of a run, over the reading times: the fault probability (%), the
// temperatures (air and process, K), the rotational speed (rpm), the torque (Nm) and the tool wear (min). On every
// chart: a shaded span where the model flags a fault (amber: tool wear, rose: heat dissipation, violet: power, teal:
// overstrain - 10-Dec), a dashed vertical line at each simulated event (Tool replacement, Cooling service ...) and a
// solid one at the reading selected now.
// No animation: the option is set again at each move of the reading selector. Colours come from readColours
// (light / dark), never written here.
// 15-Dec: with the Isolation Forest's results (an older ML run has none: the option is then as before), one more
// series 'Unusual readings': a ringed dot on each unusual reading and a hatched-grey stretch with the word 'Alarm' where 3
// or more unusual readings in a row make an alarm. The tooltip adds the reading's status.
import type { MaintenanceEvent, MaintenanceReading } from '../maintenanceTypes'
import {
  alarmSpans, axisTime, crossesDays, deviationText, faultName, flaggedSpans, hasAnomaly, nearestReading, probabilityPct,
  resultText, statusText,
} from '../components/maintenanceData'
import type { EChartsCoreOption } from './echarts'
import { type Colours, FONT, escapeHtml, fade } from './chartOption'

export type ReadingChartKind = 'probability' | 'temperatures' | 'speed' | 'torque' | 'wear'

interface Line { name: string; value: (r: MaintenanceReading) => number; colour: (c: Colours) => string }
export interface ReadingChart { kind: ReadingChartKind; title: string; unit: string; lines: Line[] }

/** The charts of a run, in the page's order (the fault probability first, full width). */
export const READING_CHARTS: ReadingChart[] = [
  { kind: 'probability', title: 'Fault probability', unit: '%', lines: [
    { name: 'Fault probability', value: (r) => probabilityPct(r.fault_probability), colour: (c) => c.series[0] },
  ] },
  { kind: 'temperatures', title: 'Temperatures', unit: 'K', lines: [
    { name: 'Air temperature', value: (r) => r.air_temp_k, colour: (c) => c.series[5] },
    { name: 'Process temperature', value: (r) => r.process_temp_k, colour: (c) => c.series[8] },
  ] },
  { kind: 'speed', title: 'Rotational speed', unit: 'rpm', lines: [
    { name: 'Rotational speed', value: (r) => r.rotational_speed_rpm, colour: (c) => c.series[1] },
  ] },
  { kind: 'torque', title: 'Torque', unit: 'Nm', lines: [
    { name: 'Torque', value: (r) => r.torque_nm, colour: (c) => c.series[3] },
  ] },
  { kind: 'wear', title: 'Tool wear', unit: 'min', lines: [
    { name: 'Tool wear', value: (r) => r.tool_wear_min, colour: (c) => c.series[7] },
  ] },
]

/** The shade of a flagged span (and its legend swatch): amber tool wear, rose heat dissipation, violet power, teal
 *  overstrain (an unknown fault: the muted grey). */
export function faultColour(type: string, colours: Colours): string {
  if (type === 'Tool Wear Failure') return colours.series[2]
  if (type === 'Heat Dissipation Failure') return colours.series[6]
  if (type === 'Power Failure') return colours.series[3]
  if (type === 'Overstrain Failure') return colours.series[1]
  return colours.muted
}

const round = (n: number, unit: string) =>
  (Number.isFinite(n) ? n.toLocaleString('en-IN', { maximumFractionDigits: unit === '%' ? 0 : 1 }) : '-')

/** A reading's value with its unit: '298.4 K', '1,512 rpm', '87%'. */
export function valueText(n: number, unit: string): string {
  return unit === '%' ? `${round(n, unit)}%` : `${round(n, unit)} ${unit}`
}

export interface ReadingOptionInput {
  chart: ReadingChart
  readings: MaintenanceReading[]
  events: MaintenanceEvent[]
  selected: number // the index of the reading selected now (-1: none)
  colours: Colours
  narrow: boolean
}

export function readingOption({ chart, readings, events, selected, colours, narrow }: ReadingOptionInput): EChartsCoreOption {
  const times = readings.map((r) => r.reading_time)
  const withDay = crossesDays(times)
  const labels = times.map((t) => axisTime(t, withDay))
  const last = readings.length - 1
  const labelled = chart.kind === 'probability' && !narrow // the event names only on the first, wide chart
  // a flagged reading stands for the time up to the next reading, so a span of one reading is still seen
  const areas = flaggedSpans(readings).map((span) => {
    const colour = faultColour(String(span.type), colours)
    const to = Math.min(span.to + 1, last)
    const from = span.from === to ? Math.max(0, to - 1) : span.from
    return [
      { xAxis: from, name: faultName(span.type), itemStyle: { color: fade(colour, colours.dark ? 0.24 : 0.16) } },
      { xAxis: to },
    ]
  })
  const eventLines = events
    .map((e) => ({ e, at: nearestReading(times, e.event_time) }))
    .filter(({ at }) => at >= 0)
    .map(({ e, at }) => ({
      xAxis: at, name: e.event_type,
      lineStyle: { color: colours.muted, type: 'dashed', width: 1.2 },
      label: labelled
        ? { show: true, formatter: e.event_type, position: 'insideEndTop', color: colours.muted, fontSize: 10.5 }
        : { show: false },
    }))
  const selectedLine = selected >= 0 && selected <= last
    ? [{ xAxis: selected, name: 'Selected reading', lineStyle: { color: colours.ink, type: 'solid', width: 1.5 }, label: { show: false } }]
    : []
  const many = chart.lines.length > 1
  const anomaly = hasAnomaly(readings) ? [anomalySeries(chart, readings, colours, labelled)] : []
  return {
    animation: false,
    textStyle: { fontFamily: FONT },
    grid: { left: 6, right: 14, top: many || labelled ? 30 : 14, bottom: 6, containLabel: true },
    ...(many ? {
      legend: { top: 0, right: 0, itemWidth: 16, itemHeight: 8, textStyle: { color: colours.muted, fontSize: 11 },
        data: chart.lines.map((l) => ({ name: l.name, icon: 'roundRect' })) },
    } : {}),
    tooltip: {
      trigger: 'axis', confine: true,
      backgroundColor: colours.surface, borderColor: colours.line, padding: [8, 10],
      textStyle: { color: colours.ink, fontSize: 12, fontFamily: FONT },
      extraCssText: 'border-radius:10px;max-width:280px;white-space:normal;',
      axisPointer: { type: 'line', lineStyle: { color: colours.muted, type: 'dashed' } },
      formatter: (params: unknown) => {
        const first = (Array.isArray(params) ? params[0] : params) as { dataIndex?: number } | undefined
        const r = readings[first?.dataIndex ?? -1]
        if (!r) return ''
        let html = `<b>${escapeHtml(labels[first?.dataIndex ?? 0])}</b>`
        for (const line of chart.lines) {
          html += `<div style="display:flex;gap:6px;align-items:center;margin-top:3px"><span style="width:8px;height:8px;border-radius:2px;background:${line.colour(colours)}"></span>`
            + `<span>${escapeHtml(line.name)}</span><b style="margin-left:auto;padding-left:12px">${escapeHtml(valueText(line.value(r), chart.unit))}</b></div>`
        }
        html += `<div style="margin-top:4px;color:${colours.muted}">Model: ${escapeHtml(resultText(r.predicted_failure_type))}</div>`
        if (r.status) {
          const why = r.unusual ? deviationText(r.top_input_label, r.deviation_pct) : ''
          html += `<div style="color:${colours.muted}">Status: ${escapeHtml(statusText(r.status, r.named_fault))}`
            + `${r.alarm ? ' (alarm)' : ''}${why ? ` - ${escapeHtml(why)}` : ''}</div>`
        }
        return html
      },
    },
    xAxis: {
      type: 'category', data: labels, boundaryGap: false,
      axisLabel: { color: colours.muted, fontSize: 10.5, hideOverlap: true },
      axisLine: { lineStyle: { color: colours.line } }, axisTick: { show: false },
    },
    yAxis: {
      type: 'value', scale: chart.kind !== 'probability',
      ...(chart.kind === 'probability' ? { min: 0, max: 100 } : {}),
      name: chart.unit === '%' ? '' : chart.unit, nameTextStyle: { color: colours.muted, fontSize: 10.5, align: 'right' },
      axisLabel: { color: colours.muted, fontSize: 10.5, formatter: (v: number) => (chart.unit === '%' ? `${v}%` : round(v, chart.unit)) },
      splitLine: { lineStyle: { color: colours.line } }, axisLine: { show: false }, axisTick: { show: false },
      splitNumber: 3,
    },
    series: [...chart.lines.map((line, i) => ({
      name: line.name, type: 'line', data: readings.map(line.value),
      symbol: 'circle', symbolSize: narrow ? 4 : 5, showSymbol: readings.length <= 120,
      itemStyle: { color: line.colour(colours) }, lineStyle: { width: 2, color: line.colour(colours) },
      emphasis: { focus: 'none', scale: 1.6 },
      // the spans and the vertical lines once per chart (on its first line)
      ...(i === 0 ? {
        markArea: { silent: true, data: areas, label: { show: labelled, color: colours.muted, fontSize: 10.5, position: 'insideTop' } },
        markLine: { silent: true, symbol: ['none', 'none'], animation: false, data: [...eventLines, ...selectedLine] },
      } : {}),
    })), ...anomaly],
  }
}

export const UNUSUAL_SERIES = 'Unusual readings'

/** 15-Dec: the Isolation Forest's marks: a ringed dot on each unusual reading (on the chart's first line) and the alarm
 *  stretches (a reading stands for the time up to the next one, as the flagged spans). */
function anomalySeries(chart: ReadingChart, readings: MaintenanceReading[], colours: Colours, labelled: boolean) {
  const last = readings.length - 1
  const line = chart.lines[0]
  const areas = alarmSpans(readings).map((span) => {
    const to = Math.min(span.to + 1, last)
    const from = span.from === to ? Math.max(0, to - 1) : span.from
    return [
      { xAxis: from, name: 'Alarm', itemStyle: { color: fade(colours.ink, colours.dark ? 0.1 : 0.06), borderColor: fade(colours.ink, 0.45), borderWidth: 1, borderType: 'dashed' } },
      { xAxis: to },
    ]
  })
  return {
    name: UNUSUAL_SERIES, type: 'scatter', z: 5,
    data: readings.map((r) => (r.unusual ? line.value(r) : null)),
    symbol: 'circle', symbolSize: 9,
    itemStyle: { color: colours.surface, borderColor: colours.ink, borderWidth: 2 },
    emphasis: { scale: 1.4 },
    tooltip: { show: false },
    markArea: { silent: true, data: areas, label: { show: labelled, color: colours.ink, fontSize: 10.5, position: 'insideBottom' } },
  }
}

/** The sentence a screen reader gets for a chart. */
export function readingChartLabel(chart: ReadingChart, readings: MaintenanceReading[]): string {
  const parts = chart.lines.map((line) => {
    const values = readings.map(line.value).filter(Number.isFinite)
    if (!values.length) return `${line.name}: no readings`
    return `${line.name} from ${valueText(values[0], chart.unit)} to ${valueText(values[values.length - 1], chart.unit)}`
      + ` (lowest ${valueText(Math.min(...values), chart.unit)}, highest ${valueText(Math.max(...values), chart.unit)})`
  })
  return `${chart.title} over ${readings.length} readings: ${parts.join('; ')}.`
}
