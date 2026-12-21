// The ECharts options of the Insights page (pure: no React, no ECharts import, so the tests can check them):
// - the sales forecast: the last 12 actual sales months as a solid line, then the 3 forecast months as a dashed
//   line that starts at the last actual month, over a soft band from the low to the high estimate (two stacked
//   lines: an invisible one up to "low", and a filled one of "high - low" on top of it); 10-Dec: the band is named
//   by its target level ("80% range", never "likely"), and the wider 95 % range - when the ML run has one - is a
//   second, lighter band behind it;
//   19-Dec: a thin, muted "Last year" line (the real net sales of the same sales months one year earlier, a gap
//   where a month is not in the data), a dashed 12-month average of the actual sales (its value in the legend), a
//   vertical line where the actual data ends ("Data to 31-Oct") and one at today's sales month ("Today"), value
//   labels on the latest actual month and the forecast months (only first / last / peak on a phone), and one
//   tooltip per month: the value, the change vs the month before and vs the same month last year, the ranges and
//   (forecast months) the top 3 product categories. One y-axis (INR) only. forecastSummary gives the card's KPIs.
// - the customer groups: a donut of the customers in each group (the tooltip adds the group's sales).
// Colours come from readColours (the app's light / dark theme), never written here.
import type { ForecastCategoryMonth, InsightsForecast, InsightsSegment } from '../types'
import type { EChartsCoreOption } from './echarts'
import { ANIMATION_MS, type Colours, FONT, escapeHtml, fade, shortValue } from './chartOption'
import { shortIndian } from './pickChart'

/** Money for a chart label or tooltip: 'INR 6.36 Cr', 'INR 24.6 L'. */
export const inrShort = (n: number) => `INR ${shortValue(n)}`

const tooltipBox = (colours: Colours) => ({
  confine: true,
  backgroundColor: colours.surface,
  borderColor: colours.line,
  padding: [8, 10],
  textStyle: { color: colours.ink, fontSize: 12, fontFamily: FONT },
  extraCssText: `border-radius:10px;box-shadow:0 8px 22px -12px ${colours.dark ? 'rgba(0,0,0,.7)' : 'rgba(17,16,16,.35)'};max-width:300px;white-space:normal;`,
})

const motion = (animate: boolean) => (animate
  ? { animation: true, animationDuration: ANIMATION_MS, animationEasing: 'cubicOut' as const }
  : { animation: false })

/** A row of the tooltip: a colour key, the name and the value. */
const tipRow = (colour: string, name: string, value: string) =>
  `<div style="display:flex;align-items:center;gap:6px;margin-top:3px"><span style="width:8px;height:8px;border-radius:2px;background:${colour}"></span>`
  + `<span>${escapeHtml(name)}</span><b style="margin-left:auto;padding-left:12px">${escapeHtml(value)}</b></div>`

/** 19-Dec: a row of the tooltip without a colour key (a change, a category). */
const tipLine = (name: string, value: string) =>
  `<div style="display:flex;align-items:center;gap:6px;margin-top:3px;padding-left:14px"><span>${escapeHtml(name)}</span>`
  + `<b style="margin-left:auto;padding-left:12px">${escapeHtml(value)}</b></div>`

const tipHeading = (text: string) => `<div style="margin-top:6px;opacity:.75">${escapeHtml(text)}</div>`

const finite = (n: number | null | undefined): n is number => typeof n === 'number' && Number.isFinite(n)

/** 19-Dec: the change from `before` to `now` in % (null when either is missing or before is 0). */
export function pctChange(now: number | null | undefined, before: number | null | undefined): number | null {
  if (!finite(now) || !finite(before) || before === 0) return null
  return ((now - before) / Math.abs(before)) * 100
}

/** A change in % for a tile or the tooltip: '+5.2%', '-3.1%', '0%'; '-' when there is none. */
export function pctText(pct: number | null | undefined): string {
  if (!finite(pct)) return '-'
  const rounded = Math.round(pct * 10) / 10
  if (rounded === 0) return '0%'
  return `${rounded > 0 ? '+' : ''}${rounded.toLocaleString('en-IN', { maximumFractionDigits: 1 })}%`
}

/** A date as the app writes it, short: '2026-10-31' -> '31-Oct' (with the year: '31-Oct-2026'). */
const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export function shortDay(iso: string | null | undefined, year = false): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? '')
  if (!m) return ''
  return `${m[3]}-${MONTH_NAMES[Number(m[2]) - 1] ?? m[2]}${year ? `-${m[1]}` : ''}`
}

/** 10-Dec: what the ranges of the forecast are called, in the chart and on the card. The range is named by the
 *  level it is made for ('80% range'); 'Estimated range' when the ML run has no backtest of its ranges (interval
 *  null). wide = the name of the wider range, or null when this forecast has none (every month needs both ends). */
export function rangeNames(forecast: InsightsForecast): { main: string; wide: string | null } {
  const interval = forecast.interval ?? null
  const months = forecast.months ?? []
  const hasWide = !!interval?.wide_pct && months.length > 0
    && months.every((m) => Number.isFinite(m.low_wide) && Number.isFinite(m.high_wide))
  return {
    main: interval ? `${interval.target_pct}% range` : 'Estimated range',
    wide: hasWide ? `${interval!.wide_pct}% range (wider)` : null,
  }
}

/** 19-Dec: the name of the average line: '12-month average' (fewer months: '8-month average'). */
export const averageName = (months: number) => `${months}-month average`

/** The series of the forecast chart and its month names (the tests check these); lowWide / bandWide are null when
 *  the forecast has no wider range. 19-Dec: lastYear (null where the month last year is not in the data; null in
 *  all = no line) and average (the mean of the actual months, null without any). */
export function forecastSeries(forecast: InsightsForecast) {
  const history = forecast.history ?? []
  const months = forecast.months ?? []
  const n = history.length
  const labels = [...history.map((h) => h.month), ...months.map((m) => m.month)]
  const gap = (count: number) => Array.from({ length: count }, () => null as number | null)
  const lastActual = n ? history[n - 1].actual : null
  // the forecast line and the band start at the last actual month, so the dashed line joins the solid one
  const join = (value: number | null) => (n ? [...gap(n - 1), value] : [])
  const wide = rangeNames(forecast).wide !== null
  const lastYear = [...history.map((h) => (finite(h.last_year) ? h.last_year : null)),
    ...months.map((m) => (finite(m.last_year) ? m.last_year : null))]
  const actuals = history.map((h) => h.actual).filter(finite)
  return {
    lowWide: wide ? [...join(lastActual), ...months.map((m) => m.low_wide as number)] : null,
    bandWide: wide ? [...join(0), ...months.map((m) => Math.max(0, (m.high_wide as number) - (m.low_wide as number)))] : null,
    labels,
    actual: [...history.map((h) => h.actual), ...gap(months.length)],
    forecast: [...join(lastActual), ...months.map((m) => m.forecast)],
    low: [...join(lastActual), ...months.map((m) => m.low)],
    band: [...join(0), ...months.map((m) => Math.max(0, m.high - m.low))],
    lastYear: lastYear.some((v) => v !== null) ? lastYear : null,
    average: actuals.length ? actuals.reduce((sum, v) => sum + v, 0) / actuals.length : null,
  }
}

type MonthPick = {
  month: string; forecast: number; low: number; high: number; low_wide: number | null; high_wide: number | null
  period_start: string; period_end: string
}

/** 19-Dec: the KPIs of the forecast card. next = the forecast of the next `count` months (6, or fewer when the run
 *  or the history has fewer) against the actual of the last `count` months; lastMonth = the latest actual month and
 *  its change vs the month before; best / weakest = the forecast months with the highest / lowest forecast (weakest
 *  null with one month); average = the mean of the actual months. Ranges are never added up over months. */
export function forecastSummary(forecast: InsightsForecast) {
  const history = forecast.history ?? []
  const months = forecast.months ?? []
  const count = Math.min(6, months.length, history.length)
  const nextTotal = months.slice(0, count).reduce((sum, m) => sum + (m.forecast || 0), 0)
  const lastTotal = history.slice(history.length - count).reduce((sum, h) => sum + (h.actual || 0), 0)
  const n = history.length
  const last = n ? history[n - 1] : null
  const before = n > 1 ? history[n - 2] : null
  const pick = (m: InsightsForecast['months'][number]): MonthPick =>
    ({ month: m.month, forecast: m.forecast, low: m.low, high: m.high, low_wide: m.low_wide ?? null, high_wide: m.high_wide ?? null,
      period_start: m.period_start, period_end: m.period_end })
  const sorted = months.filter((m) => finite(m.forecast)).map((m, i) => ({ m, i }))
    .sort((a, b) => b.m.forecast - a.m.forecast || a.i - b.i)
  const { average } = forecastSeries(forecast)
  return {
    count,
    nextTotal: count ? nextTotal : null,
    lastTotal: count ? lastTotal : null,
    nextChangePct: count ? pctChange(nextTotal, lastTotal) : null,
    lastMonth: last ? { month: last.month, actual: last.actual, previous: before?.month ?? null,
      changePct: pctChange(last.actual, before?.actual) } : null,
    best: sorted.length ? pick(sorted[0].m) : null,
    weakest: sorted.length > 1 ? pick(sorted[sorted.length - 1].m) : null,
    average,
    averageMonths: history.filter((h) => finite(h.actual)).length,
  }
}

/** 19-Dec: the forecast months (0-based, of `months`) that get a value label: all of them, or on a phone (narrow)
 *  only the first, the last and the peak, so the labels never crowd. */
export function labelledMonths(forecast: InsightsForecast, narrow: boolean): number[] {
  const months = forecast.months ?? []
  if (!months.length) return []
  if (!narrow) return months.map((_, i) => i)
  const peak = months.reduce((best, m, i) => (m.forecast > months[best].forecast ? i : best), 0)
  return [...new Set([0, peak, months.length - 1])].sort((a, b) => a - b)
}

/** 19-Dec: the index (of the chart's months) of the forecast month today falls in, or -1 (today is in no month
 *  drawn, or the date is unknown). */
export function todayIndex(forecast: InsightsForecast, today: string | null | undefined): number {
  const day = /^\d{4}-\d{2}-\d{2}/.exec(today ?? '')?.[0]
  if (!day) return -1
  const months = forecast.months ?? []
  const at = months.findIndex((m) => m.period_start <= day && day <= m.period_end)
  return at < 0 ? -1 : (forecast.history ?? []).length + at
}

/** 19-Dec: what the forecast chart knows besides the forecast: the top categories of each forecast month (read
 *  once per page, /api/insights?forecast_categories=1; null = not known), the newest data date (data_to) and
 *  today ('YYYY-MM-DD'; the page passes the local date, tests a fixed one). */
export type ForecastExtras = {
  categories?: ForecastCategoryMonth[] | null
  dataTo?: string | null
  today?: string | null
}

export function forecastOption(forecast: InsightsForecast, colours: Colours, narrow: boolean, animate: boolean,
  extras: ForecastExtras = {}): EChartsCoreOption {
  const { labels, actual, forecast: ahead, low, band, lowWide, bandWide, lastYear, average } = forecastSeries(forecast)
  const names = rangeNames(forecast)
  const history = forecast.history ?? []
  const n = history.length
  const months = forecast.months ?? []
  const actualColour = colours.series[0]
  const aheadColour = colours.series[1]
  // the comparison lines are neutral (no series hue): last year solid and faint, the average dashed
  const lastYearColour = fade(colours.muted, colours.dark ? 0.75 : 0.6)
  const averageColour = colours.muted
  const avgName = averageName(history.filter((h) => finite(h.actual)).length)
  const labelled = new Set(labelledMonths(forecast, narrow).map((i) => n + i))
  const byCategory = new Map((extras.categories ?? []).map((c) => [c.sales_month.trim().toLowerCase(), c]))
  const today = todayIndex(forecast, extras.today)
  const dataTo = shortDay(extras.dataTo)
  const valueLabel = (show: (i: number) => boolean) => ({
    show: true, position: 'top' as const, distance: 6, color: colours.ink, fontSize: 11, fontFamily: FONT,
    formatter: (p: { dataIndex: number; value: unknown }) => (show(p.dataIndex) && finite(p.value as number) ? shortValue(p.value as number) : ''),
  })
  const markLabel = (text: string, align: 'left' | 'right') => ({
    show: !!text, formatter: text, position: 'end' as const, align, padding: align === 'left' ? [0, 0, 0, 4] : [0, 4, 0, 0],
    color: colours.muted, fontSize: 11, fontFamily: FONT,
  })
  // the vertical lines: where the actual data ends (the last actual month) and today's sales month; on a phone the
  // data-end label is left out when the two lines are close
  const marks = [
    ...(n && months.length ? [{
      name: 'Data ends', xAxis: labels[n - 1],
      lineStyle: { color: colours.muted, type: 'dashed', width: 1 },
      label: markLabel(narrow && today >= 0 && today - (n - 1) <= 3 ? '' : dataTo ? `Data to ${dataTo}` : 'Actual ends', 'right'),
    }] : []),
    ...(today >= 0 ? [{
      name: 'Today', xAxis: labels[today],
      lineStyle: { color: colours.ink, opacity: 0.55, type: 'solid', width: 1 },
      label: markLabel('Today', 'left'),
    }] : []),
  ]
  return {
    ...motion(animate),
    textStyle: { fontFamily: FONT },
    grid: { left: 8, right: 16, top: narrow ? 58 : 50, bottom: 8, containLabel: true },
    legend: {
      ...(narrow ? { type: 'scroll', left: 0, pageIconColor: colours.muted, pageIconInactiveColor: colours.line,
        pageTextStyle: { color: colours.muted } } : {}),
      top: 0, right: 0, itemWidth: 18, itemHeight: 8, itemGap: 14, textStyle: { color: colours.muted, fontSize: 11.5 },
      data: [
        { name: 'Actual', icon: 'roundRect' },
        { name: 'Forecast', icon: 'roundRect' },
        ...(lastYear ? [{ name: 'Last year', icon: 'roundRect' }] : []),
        { name: names.main, icon: 'rect' },
        ...(names.wide ? [{ name: names.wide, icon: 'rect' }] : []),
        ...(average !== null ? [{ name: avgName, icon: 'roundRect' }] : []),
      ],
      // the average's value in the legend: '12-month average 5.55 Cr'
      formatter: (name: string) => (name === avgName && average !== null ? `${name} ${shortValue(average)}` : name),
    },
    tooltip: {
      ...tooltipBox(colours),
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: colours.muted, type: 'dashed' } },
      formatter: (params: unknown) => {
        const first = (Array.isArray(params) ? params[0] : params) as { dataIndex?: number } | undefined
        const i = first?.dataIndex ?? -1
        if (i < 0 || i >= labels.length) return ''
        const isActual = i < n
        const value = isActual ? actual[i] : months[i - n].forecast
        // the month before: an actual month, or (the first forecast month) the last actual one
        const previous = i === 0 ? null : isActual ? actual[i - 1] : i === n ? actual[n - 1] : months[i - n - 1].forecast
        const before = lastYear?.[i] ?? null
        let html = `<b>${escapeHtml(labels[i])}</b> <span style="opacity:.7">${isActual ? 'actual' : 'forecast'}</span>`
        html += tipRow(isActual ? actualColour : aheadColour, isActual ? 'Actual' : 'Forecast', finite(value) ? inrShort(value) : '-')
        if (i > 0) html += tipLine(`vs ${labels[i - 1]}${i === n ? ' (actual)' : ''}`, pctText(pctChange(value, previous)))
        // the same month last year (only when the reply has last-year values at all)
        if (lastYear) {
          html += tipLine('vs same month last year', pctText(pctChange(value, before)))
          html += tipRow(lastYearColour, 'Last year', finite(before) ? inrShort(before) : 'not in the data')
        }
        if (!isActual) {
          const m = months[i - n]
          html += tipRow(fade(aheadColour, 0.35), names.main, `${shortValue(m.low)} – ${shortValue(m.high)}`)
          if (names.wide) html += tipRow(fade(aheadColour, 0.16), names.wide, `${shortValue(m.low_wide as number)} – ${shortValue(m.high_wide as number)}`)
          const split = byCategory.get(m.month.trim().toLowerCase())
          if (split?.top?.length) {
            html += tipHeading('Top product categories (forecast)')
            html += split.top.slice(0, 3).map((c) => tipLine(c.category, inrShort(c.forecast_inr))).join('')
          }
        }
        return html
      },
    },
    xAxis: {
      type: 'category', data: labels, boundaryGap: false,
      axisLabel: { color: colours.muted, fontSize: 11, hideOverlap: true, formatter: (text: string) => (narrow ? String(text).slice(0, 3) : String(text)) },
      axisLine: { lineStyle: { color: colours.line } }, axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: colours.muted, fontSize: 11, formatter: (v: number) => shortIndian(v) },
      splitLine: { lineStyle: { color: colours.line } }, axisLine: { show: false }, axisTick: { show: false },
    },
    series: [
      // 10-Dec: the wider range first (so it lies behind): its own stack, a lighter fill
      ...(names.wide && lowWide && bandWide ? [
        {
          name: 'Low (wider)', type: 'line', data: lowWide, stack: 'wide', symbol: 'none', silent: true, connectNulls: false,
          lineStyle: { opacity: 0 }, tooltip: { show: false }, emphasis: { disabled: true },
        },
        {
          name: names.wide, type: 'line', data: bandWide, stack: 'wide', symbol: 'none', silent: true,
          lineStyle: { opacity: 0 }, itemStyle: { color: fade(aheadColour, 0.16) },
          areaStyle: { color: fade(aheadColour, colours.dark ? 0.11 : 0.08) }, tooltip: { show: false }, emphasis: { disabled: true },
        },
      ] : []),
      {
        // the bottom of the band: an invisible line up to the low estimate
        name: 'Low', type: 'line', data: low, stack: 'band', symbol: 'none', silent: true, connectNulls: false,
        lineStyle: { opacity: 0 }, tooltip: { show: false }, emphasis: { disabled: true },
      },
      {
        name: names.main, type: 'line', data: band, stack: 'band', symbol: 'none', silent: true,
        lineStyle: { opacity: 0 }, itemStyle: { color: fade(aheadColour, 0.35) },
        areaStyle: { color: fade(aheadColour, colours.dark ? 0.22 : 0.16) }, tooltip: { show: false }, emphasis: { disabled: true },
      },
      {
        name: 'Actual', type: 'line', data: actual, smooth: 0.3, symbol: 'circle', symbolSize: narrow ? 5 : 7,
        itemStyle: { color: actualColour, borderColor: colours.surface, borderWidth: 2 },
        lineStyle: { width: 2.5, color: actualColour },
        areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [{ offset: 0, color: fade(actualColour, 0.16) }, { offset: 1, color: fade(actualColour, 0) }] } },
        // 19-Dec: the value of the latest actual month
        label: valueLabel((i) => i === n - 1),
      },
      {
        name: 'Forecast', type: 'line', data: ahead, smooth: 0.3, symbol: 'circle', symbolSize: narrow ? 5 : 7,
        itemStyle: { color: aheadColour, borderColor: colours.surface, borderWidth: 2 },
        lineStyle: { width: 2.5, color: aheadColour, type: 'dashed' },
        // 19-Dec: the value of each forecast month (first / last / peak on a phone); a label that would overlap is hidden
        label: valueLabel((i) => labelled.has(i)),
        labelLayout: { hideOverlap: true },
        markLine: { symbol: 'none', silent: true, animation: false, data: marks },
      },
      // 19-Dec: the comparison lines, drawn under the others (z 1)
      ...(lastYear ? [{
        name: 'Last year', type: 'line', data: lastYear, smooth: 0.3, symbol: 'none', connectNulls: false, z: 1,
        itemStyle: { color: lastYearColour }, lineStyle: { width: 1.5, color: lastYearColour },
        emphasis: { disabled: true },
      }] : []),
      ...(average !== null ? [{
        name: avgName, type: 'line', data: labels.map(() => average), symbol: 'none', silent: true, z: 1,
        itemStyle: { color: averageColour }, lineStyle: { width: 1, color: averageColour, type: 'dashed', opacity: 0.8 },
        tooltip: { show: false }, emphasis: { disabled: true },
      }] : []),
    ],
  }
}

/** The donut of the customer groups: customers per group; the tooltip adds the sales. */
export function segmentsOption(segments: InsightsSegment[], colours: Colours, narrow: boolean, animate: boolean): EChartsCoreOption {
  const total = segments.reduce((sum, s) => sum + (s.customers || 0), 0)
  return {
    ...motion(animate),
    color: colours.series,
    textStyle: { fontFamily: FONT },
    tooltip: {
      ...tooltipBox(colours),
      trigger: 'item',
      formatter: (params: unknown) => {
        const p = params as { dataIndex?: number; color?: string }
        const s = segments[p.dataIndex ?? -1]
        if (!s) return ''
        const share = total > 0 ? Math.round((s.customers / total) * 100) : 0
        return `<b>${escapeHtml(s.segment_name)}</b>`
          + tipRow(String(p.color ?? colours.series[0]), 'Customers', `${s.customers.toLocaleString('en-IN')} (${share}%)`)
          + tipRow(String(p.color ?? colours.series[0]), 'Sales', inrShort(s.sales_inr))
      },
    },
    series: [{
      type: 'pie', name: 'Customers', radius: narrow ? ['48%', '78%'] : ['52%', '80%'], center: ['50%', '50%'],
      avoidLabelOverlap: true, label: { show: false }, labelLine: { show: false },
      itemStyle: { borderColor: colours.surface, borderWidth: 2, borderRadius: 4 },
      emphasis: { scale: true, scaleSize: 4 },
      data: segments.map((s) => ({ name: s.segment_name, value: s.customers })),
    }],
    // the total in the middle of the ring is HTML laid over the chart (InsightsChart), so no title component
  }
}
