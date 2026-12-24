// 22-Dec: the failure forecast of the Machines flow of Machine Maintenance (pure: no React, no ECharts import, so the tests
// can check it): forecastOption draws the share of runs flagged per 14 days (24-Dec: the machine card's counting, runs not readings) of the newer and
// the older machine of one type (solid; 14 days without a run are a gap, never 0 %) and the forecast (dashed, those
// blocks shaded): the machine's one-year average, so it is a level line and does not start at the last point - one
// chart; a type with one usable machine draws that one alone. Colours come from readColours (light / dark), never written here.
import type { ForecastSeries } from '../maintenanceTypes'
import type { EChartsCoreOption } from './echarts'
import { type Colours, FONT, escapeHtml, fade } from './chartOption'

const num = (n: number | null | undefined, digits = 1) =>
  (Number.isFinite(n) ? (n as number).toLocaleString('en-IN', { maximumFractionDigits: digits }) : '-')

function tooltip(colours: Colours, formatter: (params: unknown) => string, trigger: 'axis' | 'item' = 'axis') {
  return {
    trigger, confine: true,
    backgroundColor: colours.surface, borderColor: colours.line, padding: [8, 10],
    textStyle: { color: colours.ink, fontSize: 12, fontFamily: FONT },
    extraCssText: 'border-radius:10px;max-width:280px;white-space:normal;',
    formatter,
  }
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** '2026-10-12' -> '12-Oct'. */
export function shortDay(iso: string | null | undefined): string {
  const m = /^\d{4}-(\d{2})-(\d{2})/.exec(iso ?? '')
  return m ? `${m[2]}-${MONTHS[Number(m[1]) - 1] ?? m[1]}` : iso || '-'
}

/** The days of a 14-day block: '12-Oct – 25-Oct', `year`: '21-Dec-2026 – 03-Jan-2027'. */
export function blockText(block: { period: string; to: string }, year = false): string {
  const day = (iso: string) => (year ? `${shortDay(iso)}-${iso.slice(0, 4)}` : shortDay(iso))
  return `${day(block.period)} – ${day(block.to)}`
}

const axis = (colours: Colours) => ({
  axisLabel: { color: colours.muted, fontSize: 10.5, hideOverlap: true },
  axisLine: { lineStyle: { color: colours.line } }, axisTick: { show: false },
})

const valueAxis = (colours: Colours, name: string, formatter?: (v: number) => string) => ({
  type: 'value', name, nameTextStyle: { color: colours.muted, fontSize: 10.5, align: 'right' },
  axisLabel: { color: colours.muted, fontSize: 10.5, ...(formatter ? { formatter } : {}) },
  splitLine: { lineStyle: { color: colours.line } }, axisLine: { show: false }, axisTick: { show: false }, splitNumber: 3,
})

/** The colour of a machine's line: the first machine the first series colour, the second another. */
export function machineColour(index: number, colours: Colours): string {
  return index === 0 ? colours.series[0] : colours.series[4]
}

/** The first day of every 14-day block on the axis: the history and forecast blocks of both machines, in order. */
export function forecastPeriods(series: ForecastSeries[]): string[] {
  const all = new Set<string>()
  for (const s of series) {
    for (const h of s.history) all.add(h.period)
    for (const f of s.forecast) all.add(f.period)
  }
  return [...all].sort()
}

export function forecastOption({ series, colours }: { series: ForecastSeries[]; colours: Colours }): EChartsCoreOption {
  const periods = forecastPeriods(series)
  const firstAhead = series.flatMap((s) => s.forecast.map((f) => f.period)).sort()[0]
  const at = (period: string) => periods.indexOf(period)
  const blocks = new Map(series.flatMap((s) => [...s.history, ...s.forecast]).map((b) => [b.period, b]))
  const lines = series.flatMap((s, i) => {
    const colour = machineColour(i, colours)
    const history: (number | null)[] = periods.map(() => null)
    for (const h of s.history) history[at(h.period)] = h.rate_pct
    const ahead: (number | null)[] = periods.map(() => null)
    for (const f of s.forecast) ahead[at(f.period)] = f.rate_pct
    return [
      { name: s.label, type: 'line', data: history, connectNulls: false, symbol: 'circle', symbolSize: 6,
        itemStyle: { color: colour }, lineStyle: { width: 2, color: colour },
        ...(i === 0 && firstAhead ? {
          markArea: { silent: true, data: [[{ xAxis: firstAhead, name: 'Forecast', itemStyle: { color: fade(colours.muted, colours.dark ? 0.14 : 0.08) } }, { xAxis: periods[periods.length - 1] }]],
            label: { show: true, color: colours.muted, fontSize: 10.5, position: 'insideTop' } },
        } : {}) },
      { name: s.label, type: 'line', data: ahead, connectNulls: true, symbol: 'emptyCircle', symbolSize: 6,
        itemStyle: { color: colour }, lineStyle: { width: 2, color: colour, type: 'dashed' } },
    ]
  })
  return {
    animation: false,
    textStyle: { fontFamily: FONT },
    grid: { left: 6, right: 14, top: 34, bottom: 6, containLabel: true },
    legend: { top: 0, right: 0, itemWidth: 16, itemHeight: 8, textStyle: { color: colours.muted, fontSize: 11 },
      data: series.map((s) => ({ name: s.label, icon: 'roundRect' })) },
    tooltip: tooltip(colours, (params) => {
      const list = (Array.isArray(params) ? params : [params]) as { axisValue?: string; seriesName?: string; value?: number | null; color?: string; seriesIndex?: number }[]
      const period = list[0]?.axisValue ?? ''
      const forecast = firstAhead !== undefined && period >= firstAhead
      const block = blocks.get(period)
      let html = `<div>Share of runs flagged</div><b>${escapeHtml(block ? blockText(block, true) : period)}</b>${forecast ? ` <span style="color:${colours.muted}">(forecast)</span>` : ''}`
      for (const s of series) {
        const mine = list.filter((p) => p.seriesName === s.label && p.value !== null && p.value !== undefined)
        const past = mine.find((p) => (p.seriesIndex ?? 0) % 2 === 0)
        const ahead = mine.find((p) => (p.seriesIndex ?? 0) % 2 === 1)
        const p = forecast ? (ahead ?? past) : (past ?? ahead)
        if (!p) {
          html += `<div style="margin-top:3px;color:${colours.muted}">${escapeHtml(s.label)}: no run</div>`
          continue
        }
        const h = forecast ? undefined : s.history.find((b) => b.period === period)
        html +=`<div style="display:flex;gap:6px;align-items:center;margin-top:3px"><span style="width:8px;height:8px;border-radius:2px;background:${p.color}"></span>`
          + `<span>${escapeHtml(String(p.seriesName))}</span><b style="margin-left:auto;padding-left:12px">${num(p.value)}%</b></div>`
        if (h?.runs) html += `<div style="color:${colours.muted};text-align:right">${h.flagged_runs} of ${h.runs} ${h.runs === 1 ? 'run' : 'runs'} flagged</div>`
      }
      return html
    }),
    xAxis: { type: 'category', data: periods, boundaryGap: false, ...axis(colours),
      axisLabel: { ...axis(colours).axisLabel, formatter: shortDay } },
    yAxis: { ...valueAxis(colours, '', (v: number) => `${v}%`), min: 0 },
    series: lines,
  }
}

/** The sentence a screen reader gets for the forecast chart. */
export function forecastLabel(series: ForecastSeries[]): string {
  return 'Share of runs flagged per 14 days: ' + series.map((s) => {
    const last = [...s.history].reverse().find((h) => h.rate_pct !== null)
    const next = s.forecast[0]
    return `${s.label} last ${num(last?.rate_pct)}%${last ? ` (${blockText(last)})` : ''}, next 14 days ${num(next?.rate_pct)}%`
  }).join('; ') + '.'
}
