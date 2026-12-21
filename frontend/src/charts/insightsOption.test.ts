// 19-Dec: the sales forecast chart of the ML Dashboard (insightsOption.ts): the KPIs of the card (forecastSummary),
// the faint "Last year" line (a gap where a month is not in the data), the dashed 12-month average with its value
// in the legend, the "Data to" and "Today" lines, the value labels (latest actual month and the forecast months;
// first / last / peak on a phone) and the one tooltip per month (value, change vs the month before and vs last
// year, the ranges, the top 3 categories of a forecast month). One y-axis only.
import { describe, expect, it } from 'vitest'
import type { ForecastCategoryMonth, InsightsForecast } from '../types'
import { readColours } from './chartOption'
import {
  type ForecastExtras, forecastOption, forecastSeries, forecastSummary, labelledMonths, pctChange, pctText, shortDay, todayIndex,
} from './insightsOption'

type Option = Record<string, any>

const HISTORY = ['Nov 2025', 'Dec 2025', 'Jan 2026', 'Feb 2026', 'Mar 2026', 'Apr 2026', 'May 2026', 'Jun 2026', 'Jul 2026',
  'Aug 2026', 'Sep 2026', 'Oct 2026']
const AHEAD = [
  ['Nov 2026', '2026-10-21', '2026-11-20', 63_600_000, 55_000_000],
  ['Dec 2026', '2026-11-21', '2026-12-20', 65_100_000, 56_000_000],
  ['Jan 2027', '2026-12-21', '2027-01-20', 61_000_000, null],          // last year not in the data
  ['Feb 2027', '2027-01-21', '2027-02-20', 58_000_000, 52_000_000],
  ['Mar 2027', '2027-02-21', '2027-03-20', 70_000_000, 60_000_000],
  ['Apr 2027', '2027-03-21', '2027-04-20', 66_000_000, 58_000_000],
] as const

const FORECAST: InsightsForecast = {
  model: 'Gradient boosting',
  mape_pct: 3.9,
  // actual 50 M + i M; last year 45 M + i M, but the first month last year is not in the data
  history: HISTORY.map((month, i) => ({ month, actual: 50_000_000 + i * 1_000_000, last_year: i === 0 ? null : 45_000_000 + i * 1_000_000 })),
  months: AHEAD.map(([month, period_start, period_end, forecast, lastYear]) => ({
    month, period_start, period_end, forecast, low: forecast - 8_000_000, high: forecast + 8_000_000,
    low_wide: forecast - 12_000_000, high_wide: forecast + 12_000_000, last_year: lastYear,
  })),
  products: [],
  interval: { target_pct: 80, wide_pct: 95, calibrated: true, tested_from: 'Nov 2025', tested_to: 'Oct 2026', coverage: [] },
}

const CATEGORIES: ForecastCategoryMonth[] = [
  { sales_month: 'Nov 2026', top: [{ category: 'Gear pumps', forecast_inr: 21_000_000 }, { category: 'Hydraulic motors', forecast_inr: 15_000_000 },
    { category: 'Coolant <pumps>', forecast_inr: 9_000_000 }], not_classified: 2_000_000, products_inr: 47_000_000 },
]

const colours = readColours('light')
const build = (narrow = false, extras: ForecastExtras = { categories: CATEGORIES, dataTo: '2026-10-31', today: '2026-12-19' }, fc = FORECAST) =>
  forecastOption(fc, colours, narrow, false, extras) as Option
const byName = (option: Option, name: string) => option.series.find((s: Option) => s.name === name)
const tip = (option: Option, i: number) => option.tooltip.formatter([{ dataIndex: i }]) as string

describe('forecast chart: the small number helpers', () => {
  it('writes a change in % with its sign, and none without a base', () => {
    expect(pctChange(110, 100)).toBeCloseTo(10)
    expect(pctChange(90, 100)).toBeCloseTo(-10)
    expect(pctChange(5, 0)).toBeNull()
    expect(pctChange(5, null)).toBeNull()
    expect(pctChange(null, 5)).toBeNull()
    expect(pctText(9.316)).toBe('+9.3%')
    expect(pctText(-3.14)).toBe('-3.1%')
    expect(pctText(0.04)).toBe('0%')
    expect(pctText(null)).toBe('-')
    expect(shortDay('2026-10-31')).toBe('31-Oct')
    expect(shortDay('2026-10-31', true)).toBe('31-Oct-2026')
    expect(shortDay(null)).toBe('')
  })
})

describe('forecast chart: the KPIs of the card', () => {
  it('the next 6 months against the last 6 actual, the last actual month, the best and the weakest month', () => {
    const k = forecastSummary(FORECAST)
    expect(k.count).toBe(6)
    expect(k.nextTotal).toBe(383_700_000)                 // 63.6 + 65.1 + 61 + 58 + 70 + 66 M
    expect(k.lastTotal).toBe(351_000_000)                 // May .. Oct 2026: 56 + ... + 61 M
    expect(pctText(k.nextChangePct)).toBe('+9.3%')
    expect(k.lastMonth).toEqual({ month: 'Oct 2026', actual: 61_000_000, previous: 'Sep 2026', changePct: expect.any(Number) })
    expect(pctText(k.lastMonth!.changePct)).toBe('+1.7%')
    expect(k.best).toMatchObject({ month: 'Mar 2027', forecast: 70_000_000, low: 62_000_000, high: 78_000_000, period_start: '2027-02-21' })
    expect(k.weakest).toMatchObject({ month: 'Feb 2027', forecast: 58_000_000 })
    expect(k.average).toBe(55_500_000)
    expect(k.averageMonths).toBe(12)
  })

  it('fewer months: the same number of months on both sides; one month has no weakest; no history, no totals', () => {
    const three = forecastSummary({ ...FORECAST, months: FORECAST.months.slice(0, 3) })
    expect(three.count).toBe(3)
    expect(three.lastTotal).toBe(180_000_000)             // Aug .. Oct 2026
    const one = forecastSummary({ ...FORECAST, months: FORECAST.months.slice(0, 1) })
    expect(one.best?.month).toBe('Nov 2026')
    expect(one.weakest).toBeNull()
    const none = forecastSummary({ ...FORECAST, history: [] })
    expect(none.count).toBe(0)
    expect(none.nextTotal).toBeNull()
    expect(none.lastMonth).toBeNull()
    expect(none.average).toBeNull()
  })
})

describe('forecast chart: the lines', () => {
  it('draws last year as a faint neutral line, with a gap where a month is not in the data (never 0)', () => {
    const option = build()
    const lastYear = byName(option, 'Last year')
    expect(lastYear.data).toHaveLength(18)
    expect(lastYear.data[0]).toBeNull()
    expect(lastYear.data[1]).toBe(46_000_000)
    expect(lastYear.data.slice(12)).toEqual([55_000_000, 56_000_000, null, 52_000_000, 60_000_000, 58_000_000])
    expect(lastYear.data).not.toContain(0)
    expect(lastYear.connectNulls).toBe(false)
    expect(lastYear.lineStyle.width).toBeLessThan(byName(option, 'Actual').lineStyle.width)
    // a muted neutral, not the colour of Actual or Forecast
    expect(lastYear.lineStyle.color).not.toBe(byName(option, 'Actual').lineStyle.color)
    expect(lastYear.lineStyle.color).not.toBe(byName(option, 'Forecast').lineStyle.color)
    expect(lastYear.lineStyle.color).toContain('rgba(')
    expect(option.legend.data.map((d: Option) => d.name)).toEqual(
      ['Actual', 'Forecast', 'Last year', '80% range', '95% range (wider)', '12-month average'])
  })

  it('no last-year values at all: no line, no legend item, no last-year rows in the tooltip', () => {
    const plain = { ...FORECAST, history: FORECAST.history.map(({ month, actual }) => ({ month, actual })),
      months: FORECAST.months.map((m) => ({ ...m, last_year: null })) }
    expect(forecastSeries(plain).lastYear).toBeNull()
    const option = build(false, undefined, plain)
    expect(byName(option, 'Last year')).toBeUndefined()
    expect(option.legend.data.map((d: Option) => d.name)).not.toContain('Last year')
    expect(tip(option, 11)).not.toContain('Last year')
    expect(tip(option, 11)).not.toContain('last year')
  })

  it('draws the 12-month average of the actual sales as a dashed line, its value in the legend', () => {
    const option = build()
    const average = byName(option, '12-month average')
    expect(average.data).toHaveLength(18)
    expect(new Set(average.data)).toEqual(new Set([55_500_000]))
    expect(average.lineStyle.type).toBe('dashed')
    expect(average.tooltip.show).toBe(false)
    expect(option.legend.formatter('12-month average')).toBe('12-month average 5.55 Cr')
    expect(option.legend.formatter('Actual')).toBe('Actual')
  })

  it('has one y-axis only (INR)', () => {
    const option = build()
    expect(Array.isArray(option.yAxis)).toBe(false)
    expect(option.series.every((s: Option) => s.yAxisIndex === undefined)).toBe(true)
  })
})

describe('forecast chart: the Data to and Today lines', () => {
  it('a line where the actual data ends and one at today\'s sales month', () => {
    expect(todayIndex(FORECAST, '2026-12-19')).toBe(13)   // Dec 2026 = 21-Nov to 20-Dec
    expect(todayIndex(FORECAST, '2026-12-21')).toBe(14)
    expect(todayIndex(FORECAST, '2028-01-01')).toBe(-1)
    expect(todayIndex(FORECAST, null)).toBe(-1)
    const marks = byName(build(), 'Forecast').markLine
    expect(marks.symbol).toBe('none')
    expect(marks.data.map((m: Option) => [m.name, m.xAxis, m.label.formatter])).toEqual([
      ['Data ends', 'Oct 2026', 'Data to 31-Oct'], ['Today', 'Dec 2026', 'Today']])
    // the two labels grow away from each other, so they never overlap
    expect(marks.data.map((m: Option) => m.label.align)).toEqual(['right', 'left'])
  })

  it('today outside the months drawn: only the data line; no data date: "Actual ends"; a phone hides the data label near Today', () => {
    const later = byName(build(false, { categories: null, dataTo: '2026-10-31', today: '2028-01-01' }), 'Forecast').markLine.data
    expect(later.map((m: Option) => m.name)).toEqual(['Data ends'])
    const noDate = byName(build(false, { categories: null, dataTo: null, today: '2028-01-01' }), 'Forecast').markLine.data
    expect(noDate[0].label.formatter).toBe('Actual ends')
    const phone = byName(build(true), 'Forecast').markLine.data
    expect(phone[0].label.show).toBe(false)
    expect(phone[1].label.formatter).toBe('Today')
  })
})

describe('forecast chart: the value labels', () => {
  it('labels the latest actual month and every forecast month, in the text colour', () => {
    const option = build()
    const actual = byName(option, 'Actual').label
    expect(actual.color).toBe(colours.ink)
    expect(actual.formatter({ dataIndex: 11, value: 61_000_000 })).toBe('6.1 Cr')
    expect(actual.formatter({ dataIndex: 10, value: 60_000_000 })).toBe('')
    const ahead = byName(option, 'Forecast')
    expect(ahead.label.color).toBe(colours.ink)
    expect(ahead.labelLayout).toEqual({ hideOverlap: true })
    expect(ahead.label.formatter({ dataIndex: 11, value: 61_000_000 })).toBe('')       // the join point: Actual has it
    expect([12, 13, 14, 15, 16, 17].map((i) => ahead.label.formatter({ dataIndex: i, value: ahead.data[i] })))
      .toEqual(['6.36 Cr', '6.51 Cr', '6.1 Cr', '5.8 Cr', '7 Cr', '6.6 Cr'])
  })

  it('on a phone only the first, the last and the peak forecast month', () => {
    expect(labelledMonths(FORECAST, true)).toEqual([0, 4, 5])                          // Nov, Mar (peak), Apr
    expect(labelledMonths(FORECAST, false)).toEqual([0, 1, 2, 3, 4, 5])
    const ahead = byName(build(true), 'Forecast')
    expect([12, 13, 14, 15, 16, 17].map((i) => ahead.label.formatter({ dataIndex: i, value: ahead.data[i] })))
      .toEqual(['6.36 Cr', '', '', '', '7 Cr', '6.6 Cr'])
  })
})

describe('forecast chart: one tooltip per month', () => {
  it('an actual month: the actual, the change vs the month before and vs the same month last year', () => {
    const text = tip(build(), 11)
    expect(text).toContain('<b>Oct 2026</b>')
    expect(text).toContain('actual')
    expect(text).toContain('INR 6.1 Cr')
    expect(text).toContain('vs Sep 2026')
    expect(text).toContain('+1.7%')
    expect(text).toContain('vs same month last year')
    expect(text).toContain('+8.9%')                                                    // 61 M vs 56 M
    expect(text).toContain('INR 5.6 Cr')
    expect(text).not.toContain('range')
    expect(text).not.toContain('categories')
  })

  it('the first actual month: no month before; its month last year not in the data', () => {
    const text = tip(build(), 0)
    expect(text).not.toContain('vs Oct 2025')
    expect(text).toContain('not in the data')
    expect(text).toMatch(/vs same month last year.*<b[^>]*>-<\/b>/)
  })

  it('a forecast month: the forecast, both changes, the 80% and 95% ranges and the top 3 categories', () => {
    const text = tip(build(), 12)
    expect(text).toContain('<b>Nov 2026</b>')
    expect(text).toContain('forecast')
    expect(text).toContain('INR 6.36 Cr')
    expect(text).toContain('vs Oct 2026 (actual)')
    expect(text).toContain('+4.3%')                                                    // 63.6 M vs the last actual 61 M
    expect(text).toContain('+15.6%')                                                   // vs 55 M last year
    expect(text).toContain('80% range')
    expect(text).toContain('5.56 Cr – 7.16 Cr')
    expect(text).toContain('95% range (wider)')
    expect(text).toContain('5.16 Cr – 7.56 Cr')
    expect(text).toContain('Top product categories (forecast)')
    expect(text).toContain('Gear pumps')
    expect(text).toContain('INR 2.1 Cr')
    expect(text).toContain('Hydraulic motors')
    expect(text).toContain('Coolant &lt;pumps&gt;')                                     // escaped
    expect(text).not.toContain('Click')                                                // no click on this chart
  })

  it('a forecast month without its month last year and without categories', () => {
    const text = tip(build(), 14)
    expect(text).toContain('vs Dec 2026')
    expect(text).toContain('-6.3%')                                                    // 61 M vs 65.1 M
    expect(text).toContain('not in the data')
    expect(text).not.toContain('Top product categories')
    // the categories are not known yet (or could not be read): no category lines, the rest stays
    const none = tip(build(false, { categories: null, dataTo: '2026-10-31', today: '2026-12-19' }), 12)
    expect(none).toContain('80% range')
    expect(none).not.toContain('Top product categories')
  })
})
