// 24-Dec: what a click on a chart asks the page assistant about (pageHelpClick.tsx), in the words and units the chart's
// tooltip shows - pure functions, one per kind of chart; the EChart box (onAsk) finds the point.
import { timeText } from '../components/maintenanceData'
import type { LifecycleChart } from '../lifecycleTypes'
import type { ForecastSeries, MaintenanceReading } from '../maintenanceTypes'
import type { AskAbout } from '../pageHelpClick'
import type { RfqCostChart } from '../rfqCostTypes'
import { chartValueText } from './lifecycleOption'
import { blockText, forecastPeriods } from './maintenanceForecastOption'
import type { ReadingChart } from './maintenanceOption'

/** A click on a chart: the point's place (of its series, or on the category axis) and its series; series null = beside the
 *  bars / between the points of a period. */
export interface ChartClick { index: number; series: number | null; dataType?: string; data?: unknown }

type Series = { name: string; values: (number | null)[] }

/** The values shown at one place of the category axis: the clicked series', else every series'. */
export function valuesAt(series: Series[], click: ChartClick, text: (value: number, series: number) => string): string {
  if (click.series !== null) {
    const one = series[click.series]
    const value = one?.values[click.index]
    if (value == null) return ''
    return `${text(value, click.series)}${series.length > 1 ? ` (${one.name})` : ''}`
  }
  const all = series.map((s, i) => ({ name: s.name, i, value: s.values[click.index] })).filter((s) => s.value != null)
  if (all.length === 1) return `${text(all[0].value as number, all[0].i)}${series.length > 1 ? ` (${all[0].name})` : ''}`
  return all.slice(0, 3).map((s) => `${s.name} ${text(s.value as number, s.i)}`).join(', ')
}

const point = (chart: string, at: string | undefined, value: string): AskAbout | null => (at && value ? { chart, at, value } : null)

export function lifecycleAsk(chart: LifecycleChart, click: ChartClick): AskAbout | null {
  if (chart.type === 'missing') return null
  const text = (value: number | null | undefined) => (value == null ? '' : chartValueText(value, chart.unit))
  if (chart.type === 'flow') {
    if (click.dataType === 'edge') {
      const link = click.data as { source?: string; target?: string; value?: number } | undefined
      const name = (key?: string) => chart.nodes.find((n) => n.key === key)?.label ?? ''
      return point(chart.title, link?.source && link.target ? `${name(link.source)} to ${name(link.target)}` : '', text(link?.value))
    }
    const key = (click.data as { name?: string } | undefined)?.name
    const node = chart.nodes.find((n) => n.key === key)
    return point(chart.title, node?.label, text(node?.value))
  }
  if (chart.type === 'funnel' || chart.type === 'composition') {
    const row = chart.type === 'funnel' ? chart.steps[click.index] : chart.parts[click.index]
    return point(chart.title, row?.label, text(row?.value))
  }
  const band = chart.type === 'trend' && chart.band ? 2 : 0 // the band's two helper series are drawn first
  const series = click.series === null || click.series < band ? null : click.series - band
  return point(chart.title, chart.categories[click.index], valuesAt(chart.series, { ...click, series }, text))
}

export function rfqCostAsk(chart: RfqCostChart, click: ChartClick): AskAbout | null {
  if (chart.type === 'donut') {
    const slice = chart.slices[click.index]
    return point(chart.title, slice?.label, slice ? chartValueText(slice.value, chart.unit) : '')
  }
  return point(chart.title, chart.categories[click.index], valuesAt(chart.series, click, (v) => chartValueText(v, chart.unit)))
}

/** The 14-day forecast of the machines of one type: a machine's past values, else its usual level ahead (dashed). */
export function forecastAsk(chart: string, series: ForecastSeries[], click: ChartClick): AskAbout | null {
  const period = forecastPeriods(series)[click.index]
  const of = (list: { period: string; to: string; rate_pct: number | null }[]) => list.find((b) => b.period === period)
  const shown = series.filter((_, i) => click.series === null || i === Math.floor(click.series / 2)) // each machine: two lines
    .map((s) => ({ label: s.label, past: of(s.history), ahead: of(s.forecast) }))
    .map((s) => ({ label: s.label, block: s.past ?? s.ahead, forecast: !s.past && !!s.ahead }))
    .filter((s) => s.block?.rate_pct != null)
  const first = shown[0]
  if (!first?.block) return null
  const value = shown.map((s) => `${s.label} ${s.block!.rate_pct!.toLocaleString('en-IN', { maximumFractionDigits: 1 })}%`).join(', ')
  return point(chart, `${blockText(first.block, true)}${first.forecast ? ', the forecast' : ''}`, value)
}

export function readingAsk(chart: ReadingChart, readings: MaintenanceReading[], click: ChartClick): AskAbout | null {
  const reading = readings[click.index]
  if (!reading) return null
  const number = (v: number) => `${v.toLocaleString('en-IN', { maximumFractionDigits: 1 })}${chart.unit === '%' ? '%' : ` ${chart.unit}`}`
  const lines = chart.lines.map((l) => ({ line: l, value: l.value(reading) })).filter((l) => Number.isFinite(l.value))
  const value = lines.map((l) => `${lines.length > 1 ? `${l.line.name.toLowerCase()} ` : ''}${number(l.value as number)}`).join(', ')
  return point(chart.title, `reading ${click.index + 1} at ${timeText(reading.reading_time)}`, value)
}
