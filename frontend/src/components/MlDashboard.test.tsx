// ML Dashboard (/ml-dashboard, every user): the 5 machine-learning results from /api/insights - the sales forecast (a
// chart of 12 actual months, then 3 forecast months over a low-high band), customers at risk, customer groups,
// (25-Nov, replaces "Bought together") the cross-sell suggestions with their product-code lookup and (25-Nov, replaces
// "Stock running out") the raw-material reorder plan; the calm note
// before the models have run, the
// red box when the call fails, the menu item, the tab title and the top bar's "New chat". 18-Nov: the cards moved here
// from ML Insights. 09-Dec: a card's "Ask about this" opens the Assistant and asks its question there once, in a new
// chat (/new?ask=<question>) - the ML Insights chat page is gone. ECharts and fetch are fakes.
import { DAY, SUGGESTIONS } from '../test/suggestions'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { forecastOption, forecastSeries, rangeNames, segmentsOption } from '../charts/insightsOption'
import { readColours } from '../charts/chartOption'
import { askPath, parseRoute } from '../router'
import { charts } from '../test/fakeEcharts'
import { callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import type { Card as AnswerData, ChatSummary, InsightsCoverage, InsightsData, InsightsForecast } from '../types'
import MlDashboard, {
  coverageCounts, coverageRow, coverageText, crore, crossSellBacktestText, dayText, daySpan, inr, monthSpan, mostUrgent,
  reorderModelText, runText,
} from './MlDashboard'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

afterEach(() => {
  charts.length = 0
})

type Option = Record<string, any>

const MONTHS = ['Nov 2025', 'Dec 2025', 'Jan 2026', 'Feb 2026', 'Mar 2026', 'Apr 2026', 'May 2026', 'Jun 2026', 'Jul 2026',
  'Aug 2026', 'Sep 2026', 'Oct 2026']

const FULL: InsightsData = {
  ready: true,
  run_at: '2026-11-17T16:00:00',
  data_to: '2026-10-31',
  forecast: {
    model: 'Holt-Winters (additive)',
    mape_pct: 8.43,
    history: MONTHS.map((month, i) => ({ month, actual: 50_000_000 + i * 1_000_000 })),
    months: [
      { month: 'Nov 2026', period_start: '2026-10-21', period_end: '2026-11-20', forecast: 63_648_019, low: 55_000_000, high: 72_000_000 },
      { month: 'Dec 2026', period_start: '2026-11-21', period_end: '2026-12-20', forecast: 65_100_000, low: 56_000_000, high: 74_500_000 },
      { month: 'Jan 2027', period_start: '2026-12-21', period_end: '2027-01-20', forecast: 61_000_000, low: 51_200_000, high: 70_800_000 },
    ],
    products: [
      { product_code: 'HM-346', product_description: 'Hydraulic motor HM-346-1B', month: 'Nov 2026', units: 420, low_units: 380, high_units: 470, forecast: 9_000_000 },
      { product_code: 'HM-346', product_description: 'Hydraulic motor HM-346-1B', month: 'Dec 2026', units: 410, low_units: 360, high_units: 455, forecast: 9_500_000 },
      { product_code: 'GP-120', product_description: 'Gear pump GP-120', month: 'Nov 2026', units: 1250, low_units: 1100, high_units: 1400, forecast: 2_462_000 },
    ],
    customers: [
      { customer_code: 'C0001', customer_name: 'Aurora Hydraulics Private Limited', month: 'Nov 2026', forecast: 12_000_000, low: 9_000_000, high: 15_000_000 },
      { customer_code: 'C0002', customer_name: 'Northern Tech Works', month: 'Nov 2026', forecast: 3_000_000, low: 2_000_000, high: 4_000_000 },
    ],
  },
  risk: {
    counts: { High: 12, Medium: 30, Low: 410 },
    customers: [
      { customer_name: 'Aurora Hydraulics Private Limited', risk_score: 87, risk_level: 'High', reason: 'No invoice for 96 days; sales down 62%',
        last_invoice_date: '2026-07-27', sales_last_3m: 1_200_000, sales_prev_3m: 3_160_000, change_pct: -62.0 },
      { customer_name: 'Northern Tech Works', risk_score: 54, risk_level: 'Medium', reason: 'Orders less often than before',
        last_invoice_date: '2026-09-02', sales_last_3m: 850_000, sales_prev_3m: 1_000_000, change_pct: -15 },
    ],
  },
  segments: [
    { segment_name: 'Loyal big buyers', customers: 48, sales_inr: 412_000_000, avg_recency_days: 12, avg_invoices: 41.2 },
    { segment_name: 'Regular', customers: 160, sales_inr: 150_000_000, avg_recency_days: 34, avg_invoices: 9.4 },
    { segment_name: 'Sleeping', customers: 92, sales_inr: 8_000_000, avg_recency_days: 210, avg_invoices: 2.1 },
  ],
  cross_sell: {
    products: 2514, suggestions: 8363, strong: 1896, strong_products: 900, stock_report_date: '2026-10-31', data_to: '2026-10-31',
    rules: [
      { product_code: 'FG00006', product_description: 'Hydraulic motor HM-346-1B', suggested_code: 'FG00020',
        suggested_description: 'Seal kit SK-12', pair_invoices: 1264, product_invoices: 2777, confidence_pct: 45.52,
        lift: 9.714, rule_score: 2.5, evidence: 'strong' },
    ],
    backtest: {
      train_period: '02-Apr-2024 - 30-Apr-2026', test_period: '01-May-2026 - 31-Oct-2026', products_with_rules: 2300,
      methods: [
        { method: 'Cross-sell rules (top 5)', used: 'Y', cases: 16367, hit_rate_pct: 19.38, precision_pct: 5.86, recall_pct: 9.04 },
        { method: 'Best sellers (top 5)', used: 'N', cases: 16367, hit_rate_pct: 16.23, precision_pct: 3.47, recall_pct: 5.47 },
      ],
    },
  },
  reorder: {
    report_date: '2026-10-31',
    materials: 465,
    counts: { Critical: 0, High: 65, Medium: 33, Low: 140, Adequate: 227 },
    priorities: [
      { priority: 'Critical', materials: 0, reorder_materials: 0, reorder_qty: 0, reorder_value: 0 },
      { priority: 'High', materials: 65, reorder_materials: 65, reorder_qty: 15_943, reorder_value: 56_938_290 },
      { priority: 'Medium', materials: 33, reorder_materials: 33, reorder_qty: 5_606, reorder_value: 16_094_460 },
      { priority: 'Low', materials: 140, reorder_materials: 0, reorder_qty: 0, reorder_value: 0 },
      { priority: 'Adequate', materials: 227, reorder_materials: 0, reorder_qty: 0, reorder_value: 0 },
    ],
    total: { materials: 98, reorder_qty: 21_549, reorder_value: 73_032_750 },
    items: [
      { material_code: 'RM0100', material_description: 'Shaft FC200 100', material_type: 'Shaft FC200', risk_priority: 'Medium',
        current_stock: 300, incoming_qty: 50, stock_position: 350, lead_time_days: 15, stock_cover_days: 40.2,
        runout_date: '2026-12-10', order_by_date: '2026-11-25', reorder_qty: 120, reorder_value: 54_000 },
      { material_code: 'RM0026', material_description: 'Cast iron housing blank 26', material_type: 'Cast iron housing blank',
        risk_priority: 'High', current_stock: 70, incoming_qty: 0, stock_position: 70, lead_time_days: 15, stock_cover_days: 11.3,
        runout_date: '2026-11-11', order_by_date: '2026-10-27', reorder_qty: 232, reorder_value: 580_000 },
      { material_code: 'RM0033', material_description: 'Cast iron housing blank 33', material_type: 'Cast iron housing blank',
        risk_priority: 'High', current_stock: 58, incoming_qty: 0, stock_position: 58, lead_time_days: 22, stock_cover_days: 11.1,
        runout_date: '2026-11-11', order_by_date: '2026-10-20', reorder_qty: 236, reorder_value: 2_076_800 },
    ],
    model: {
      name: 'Gradient Boosting', wape_pct: 10.49, test_months: 'Aug 2026 - Oct 2026', models: 4,
      compared: [{ model: 'Gradient Boosting', wape_pct: 10.49 }, { model: 'Random Forest', wape_pct: 10.8 },
        { model: 'Extra Trees', wape_pct: 10.87 }, { model: 'Average of the last 6 months', wape_pct: 11.57 }],
    },
    months: [
      { month: 'Nov 2026', month_start: '2026-11-01', forecast_qty: 76_622.111 },
      { month: 'Dec 2026', month_start: '2026-12-01', forecast_qty: 75_190.288 },
      { month: 'Jan 2027', month_start: '2027-01-01', forecast_qty: 72_245.65 },
    ],
  },
}

const REORDER = 'Raw-material reorder plan'
const CROSS_SELL = 'Cross-sell suggestions'
const LOOKUP = {
  product_code: 'FG00006',
  product: { product_code: 'FG00006', product_description: 'Gear pump GP-6', product_category: 'Gear pumps' },
  suggestions: [
    { suggestion_rank: 1, suggested_code: 'FG00020', suggested_description: 'Seal kit SK-20', suggested_category: 'Spares',
      pair_invoices: 33, product_invoices: 777, support_pct: 0.0104, confidence_pct: 4.25, lift: 9.71, evidence: 'strong',
      suggested_stock: 1250, suggested_incoming: 0, stock_report_date: '2026-10-31' },
    { suggestion_rank: 2, suggested_code: 'FG02434', suggested_description: null, suggested_category: 'Spares',
      pair_invoices: 4, product_invoices: 777, support_pct: 0.001, confidence_pct: 0.51, lift: 3.1, evidence: 'weak',
      suggested_stock: 0, suggested_incoming: 40, stock_report_date: '2026-10-31' },
  ],
  error: null,
}

const card = (name: string) => within(screen.getByRole('region', { name }))
/** The page's results (the 5 cards). */
const results = () => within(screen.getByRole('region', { name: 'ML results' }))
const where = () => window.location.pathname + window.location.search

async function openPage(body: unknown = FULL, status = 200) {
  const fetch = fakeFetch({ '/api/insights': { status, body }, ...SUGGESTIONS })
  renderAt('/ml-dashboard', <MlDashboard />)
  return fetch
}

const RISK = DAY.ml.risk as string
const CATEGORIES_URL = '/api/insights?forecast_categories=1'

describe('ML Dashboard: the formats', () => {
  it('writes dates, the run time and money the app\'s way', () => {
    expect(dayText('2026-10-31')).toBe('31-Oct-2026')
    expect(dayText(null)).toBe('-')
    expect(runText('2026-11-17T16:00:00')).toBe('17-Nov-2026, 4:00 PM')
    expect(runText('2026-11-17T09:05:00')).toBe('17-Nov-2026, 9:05 AM')
    expect(inr(63_648_019)).toBe('INR 6.36 Cr')
    expect(inr(2_462_000)).toBe('INR 24.6 L')
    expect(crore(63_648_019)).toBe('6.36')
  })

  it('lists the most urgent raw materials first: by priority, then the fewest days left', () => {
    expect(mostUrgent(FULL.reorder!.items).map((r) => r.material_code)).toEqual(['RM0033', 'RM0026', 'RM0100'])
  })

  it('writes the reorder model line', () => {
    expect(monthSpan('Aug 2026 - Oct 2026')).toBe('Aug–Oct 2026')
    expect(monthSpan('Nov 2026 - Jan 2027')).toBe('Nov 2026–Jan 2027')
    expect(monthSpan('last 3 months')).toBe('last 3 months')
    expect(reorderModelText(FULL.reorder!.model)).toBe('Gradient Boosting, WAPE 10.49 % on Aug–Oct 2026, best of 4')
    expect(reorderModelText({ name: 'Random Forest', wape_pct: 10.8, test_months: '', models: 1 })).toBe('Random Forest, WAPE 10.80 %')
    expect(reorderModelText(null)).toBe('')
  })

  it('writes the cross-sell backtest line', () => {
    expect(daySpan('01-May-2026 - 31-Oct-2026')).toBe('May–Oct 2026')
    expect(daySpan('01-Nov-2025 - 30-Apr-2026')).toBe('Nov 2025–Apr 2026')
    expect(daySpan('last 6 months')).toBe('last 6 months')
    expect(crossSellBacktestText(FULL.cross_sell!.backtest)).toBe('Hit Rate@5 19.38 % vs 16.23 % for best sellers, May–Oct 2026')
    const rulesOnly = { ...FULL.cross_sell!.backtest!, methods: [FULL.cross_sell!.backtest!.methods[0]] }
    expect(crossSellBacktestText(rulesOnly)).toBe('Hit Rate@5 19.38 %, May–Oct 2026')
    expect(crossSellBacktestText(null)).toBe('')
  })
})

describe('MlDashboard', () => {
  it('shows all 5 cards with their numbers and counts', async () => {
    const fetch = await openPage()
    expect(await screen.findByText(/Estimates by machine-learning models on the data up to 31-Oct-2026 · last run 17-Nov-2026, 4:00 PM/))
      .toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith('/api/insights', expect.objectContaining({ method: 'GET' }))
    expect(results().getAllByRole('region').map((r) => r.getAttribute('aria-label'))).toEqual([
      'Sales forecast', 'Customers at risk', 'Customer groups', CROSS_SELL, REORDER,
    ])

    // 1. the forecast: 19-Dec the KPI row (the best month with its range and dates), the accuracy, the products on a click
    const forecast = card('Sales forecast')
    const best = within(forecast.getByRole('list', { name: 'Forecast summary' })).getAllByRole('listitem')[2]
    expect(best).toHaveTextContent('Best forecast month · Dec 2026')
    expect(best).toHaveTextContent('21-Nov-2026 to 20-Dec-2026')
    expect(best).toHaveTextContent('INR 6.51 Cr')
    expect(best).toHaveTextContent('Estimated range: 5.60 – 7.45 Cr')     // 10-Dec: no "likely"; this run has no backtest of its ranges
    expect(forecast.getByText('Point forecast backtest error: about 8.4% (MAPE) on the last 6 months, company total')).toBeInTheDocument()
    expect(forecast.queryByRole('table')).not.toBeInTheDocument()
    fireEvent.click(forecast.getByRole('button', { name: 'Show the top 2 product forecasts' }))
    const products = forecast.getByRole('table', { name: 'Top product forecasts' })
    const rows = within(products).getAllByRole('row')
    expect(rows[0]).toHaveTextContent('ProductNov 2026Dec 2026Jan 2027All 3 months')
    expect(rows[1]).toHaveTextContent('Gear pump GP-120')                      // the most units first (24-Nov)
    expect(rows[1]).toHaveTextContent('1,250 units')
    expect(rows[1]).toHaveTextContent('Range: 1,100 – 1,400INR 24.6 L')
    expect(rows[2]).toHaveTextContent('Hydraulic motor HM-346-1B')
    expect(rows[2]).toHaveTextContent('830 units')                             // its 2 months together
    fireEvent.click(forecast.getByRole('button', { name: 'Show the top 2 customer forecasts' }))
    const customers = within(forecast.getByRole('table', { name: 'Top customer forecasts' })).getAllByRole('row')
    expect(customers[0]).toHaveTextContent('Customer')
    expect(customers[1]).toHaveTextContent('Aurora Hydraulics Private Limited')
    expect(customers[1]).toHaveTextContent('INR 1.2 CrRange: 90 L – 1.5 Cr')

    // 2. customers at risk
    const risk = card('Customers at risk')
    expect(within(risk.getByRole('list', { name: 'Customers by risk' })).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['High12', 'Medium30', 'Low410'])
    const aurora = risk.getByRole('row', { name: /Aurora Hydraulics/ })
    expect(aurora).toHaveTextContent('87of 100, High')
    expect(aurora).toHaveTextContent('27-Jul-2026')
    expect(aurora).toHaveTextContent('INR 12 L')
    expect(aurora).toHaveTextContent('INR 31.6 L')
    expect(aurora).toHaveTextContent('-62%')

    // 3. customer groups: the donut and a line per group
    const groups = card('Customer groups')
    expect(within(groups.getByRole('list', { name: 'Customer groups' })).getAllByRole('listitem')).toHaveLength(3)
    expect(groups.getByText('Loyal big buyers').closest('li')).toHaveTextContent('INR 41.2 Cr')
    expect(groups.getByText('Loyal big buyers').closest('li'))
      .toHaveTextContent('48 customers (16%) · last bought about 12 days ago · 41.2 invoices each on average')

    // 4. cross-sell suggestions (25-Nov): the counts, the backtest, the strongest rules, the note
    const cross = card(CROSS_SELL)
    expect(within(cross.getByRole('list', { name: 'Cross-sell in numbers' })).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['Products with suggestions2,514up to 5 suggestions each', 'Strong suggestions1,896of 8,363 · seen on 5+ invoices'])
    expect(cross.getByText('Backtest: Hit Rate@5 19.38 % vs 16.23 % for best sellers, May–Oct 2026')).toBeInTheDocument()
    expect(cross.getByText(/in 19.38 % of 16,367 cases · Precision@5 5.86 % \(best sellers 3.47 %\) · Recall@5 9.04 % \(best sellers 5.47 %\)/))
      .toBeInTheDocument()
    const rule = within(cross.getByRole('table', { name: 'Strongest cross-sell suggestions' })).getByRole('row', { name: /Seal kit/ })
    expect(rule).toHaveTextContent('Hydraulic motor HM-346-1B→ suggest Seal kit SK-121,26445.52%9.71×strong')
    expect(cross.getByText(/a purchase association, not proven\s+compatibility/)).toHaveTextContent(
      'Only products in stock or on order are suggested (stock report of 31-Oct-2026).')
    expect(cross.getByRole('textbox', { name: 'Product code' })).toHaveValue('')

    // 5. the raw-material reorder plan: the total and the use forecast, the priorities, the most urgent first, the model
    const reorder = card(REORDER)
    expect(reorder.getByText(/the stock report of 31-Oct-2026/)).toBeInTheDocument()
    const tiles = within(reorder.getByRole('list', { name: 'To reorder and the use forecast' })).getAllByRole('listitem')
    expect(tiles.map((li) => li.textContent)).toEqual([
      'To reorder98 materials21,549 units · INR 7.3 Cr',
      'Nov 202676,622 unitsForecast use, all raw materials',
      'Dec 202675,190 unitsForecast use, all raw materials',
      'Jan 202772,246 unitsForecast use, all raw materials',
    ])
    const summary = within(reorder.getByRole('table', { name: 'Reorder by priority' })).getAllByRole('row')
    expect(summary.map((row) => row.textContent)).toEqual([
      'PriorityRaw materialsTo reorderUnitsValue',
      'Critical000-',
      'High656515,943INR 5.69 Cr',
      'Medium33335,606INR 1.61 Cr',
      'Low14000-',
      'Adequate22700-',
      'All4659821,549INR 7.3 Cr',
    ])
    expect(summary[2]).toHaveAttribute('title', 'Runs out within the supplier lead time, before a new order can arrive')
    const urgent = within(reorder.getByRole('table', { name: 'Most urgent raw materials' })).getAllByRole('row')
    expect(urgent[0]).toHaveTextContent('Raw materialPriorityIn stockDays leftRuns outOrder byReorder qtyReorder value')
    expect(urgent[1]).toHaveTextContent('Cast iron housing blank 33RM0033High581111-Nov-202620-Oct-2026 (already past)236INR 20.8 L')
    expect(within(urgent[1]).getByText('20-Oct-2026').closest('td')).toHaveAttribute('title', 'Before the stock report of 31-Oct-2026 - order now')
    expect(urgent[2]).toHaveTextContent('RM0026')
    expect(urgent[3]).toHaveTextContent('Shaft FC200 100RM0100Medium300+50 on order4010-Dec-202625-Nov-2026120INR 54 K')
    expect(urgent[3]).not.toHaveTextContent('already past')
    expect(reorder.getByText('Use forecast model: Gradient Boosting, WAPE 10.49 % on Aug–Oct 2026, best of 4')).toBeInTheDocument()
  })

  it('draws the forecast: 12 actual months, then 3 forecast months over the low-high band', async () => {
    await openPage()
    await waitFor(() => expect(charts.some((c) => c.option?.series?.some((s: Option) => s.name === 'Forecast'))).toBe(true))
    const chart = charts.find((c) => c.option?.series?.some((s: Option) => s.name === 'Forecast'))!
    const option = chart.option as Option
    const byName = (name: string) => option.series.find((s: Option) => s.name === name)
    expect(option.xAxis.data).toEqual([...MONTHS, 'Nov 2026', 'Dec 2026', 'Jan 2027'])
    const actual = byName('Actual').data as (number | null)[]
    expect(actual.filter((v) => v !== null)).toHaveLength(12)
    expect(actual.slice(12)).toEqual([null, null, null])
    const ahead = byName('Forecast')
    expect(ahead.lineStyle.type).toBe('dashed')
    expect(ahead.data.slice(12)).toEqual([63_648_019, 65_100_000, 61_000_000])
    expect(ahead.data[11]).toBe(actual[11])                                   // joins the last actual month
    expect(ahead.data.slice(0, 11).every((v: unknown) => v === null)).toBe(true)
    // the band: an invisible line up to "low", and "high - low" stacked on it, filled
    expect(byName('Low').stack).toBe('band')
    expect(byName('Low').data.slice(12)).toEqual([55_000_000, 56_000_000, 51_200_000])
    expect(byName('Estimated range').stack).toBe('band')
    expect(byName('Estimated range').data.slice(12)).toEqual([17_000_000, 18_500_000, 19_600_000])
    expect(byName('Estimated range').areaStyle).toBeTruthy()
    // no wider band; no last-year values in this reply, so no Last year line (19-Dec); the 12-month average
    expect(option.series.map((s: Option) => s.name)).toEqual(['Low', 'Estimated range', 'Actual', 'Forecast', '12-month average'])
    expect(option.tooltip.formatter([{ dataIndex: 12 }])).toContain('INR 6.36 Cr')
    expect(option.tooltip.formatter([{ dataIndex: 12 }])).toContain('5.5 Cr – 7.2 Cr')
    expect(screen.getByRole('img', { name: /Nov 2026 INR 6.36 Cr \(Estimated range 5.50 to 7.20 Cr\)/ })).toBeInTheDocument()

    // the donut of the customer groups
    const donut = charts.find((c) => c.types().includes('pie'))!
    expect(donut.option!.series[0].data).toEqual([
      { name: 'Loyal big buyers', value: 48 }, { name: 'Regular', value: 160 }, { name: 'Sleeping', value: 92 },
    ])
  })

  it('builds the options in the theme\'s colours, light and dark', () => {
    const light = forecastOption(FULL.forecast!, readColours('light'), false, false) as Option
    const dark = forecastOption(FULL.forecast!, readColours('dark'), false, false) as Option
    expect(light.series[2].lineStyle.color).not.toBe(dark.series[2].lineStyle.color)
    expect(forecastSeries(FULL.forecast!).band.slice(11)).toEqual([0, 17_000_000, 18_500_000, 19_600_000])
    const pie = segmentsOption(FULL.segments!, readColours('light'), false, false) as Option
    expect(pie.tooltip.formatter({ dataIndex: 0, color: '#000000' })).toContain('INR 41.2 Cr')
  })

  it('each card has an "Ask about this" button with the question of the AI; a click opens the Assistant to ask it once', async () => {
    const fetch = await openPage()
    await screen.findByRole('region', { name: 'Sales forecast' })
    // 10-Dec: the questions are the AI's of the day (GET /api/suggestions) - none is written in the code
    const buttons = await waitFor(() => {
      const found = results().getAllByRole('button', { name: /^Ask about this/ })
      expect(found).toHaveLength(5)
      return found
    })
    expect(buttons.map((b) => b.getAttribute('title'))).toEqual([
      DAY.ml.forecast, DAY.ml.risk, DAY.ml.segments, DAY.ml.cross_sell, DAY.ml.reorder,
    ].map((q) => `Ask: ${q}`))

    fireEvent.click(card('Customers at risk').getByRole('button', { name: `Ask about this: ${RISK}` }))
    expect(where()).toBe(askPath(RISK))
    expect(parseRoute(window.location.pathname, window.location.search)).toEqual({ kind: 'new', q: '', ask: RISK })
    // nothing is asked on this page itself
    // (19-Dec: and the top categories of the forecast months, for the chart's tooltip - no AI call either)
    expect(fetch.mock.calls.map(([url]) => url).sort()).toEqual(['/api/insights', CATEGORIES_URL, '/api/suggestions'])
  })

  it('10-Dec: a card the AI wrote no question for has no Ask button', async () => {
    fakeFetch({ '/api/insights': { body: FULL }, '/api/suggestions': { body: { ...DAY, ml: { risk: RISK } } } })
    renderAt('/ml-dashboard', <MlDashboard />)
    await waitFor(() => expect(results().getAllByRole('button', { name: /^Ask about this/ })).toHaveLength(1))
    expect(card('Customers at risk').getByRole('button', { name: `Ask about this: ${RISK}` })).toBeInTheDocument()
    expect(card('Sales forecast').queryByRole('button', { name: /^Ask about this/ })).toBeNull()
  })



  it('shows "Show all" when a table has more rows than it shows first', async () => {
    const many = Array.from({ length: 10 }, (_, i) => ({ ...FULL.cross_sell!.rules[0], suggested_code: `SK-${i}`, suggested_description: `Seal kit ${i}` }))
    await openPage({ ...FULL, cross_sell: { ...FULL.cross_sell!, rules: many } })
    const cross = within(await screen.findByRole('region', { name: CROSS_SELL }))
    const table = () => within(cross.getByRole('table', { name: 'Strongest cross-sell suggestions' }))
    expect(table().getAllByRole('row')).toHaveLength(1 + 8)
    fireEvent.click(cross.getByRole('button', { name: 'Show all 10' }))
    expect(table().getAllByRole('row')).toHaveLength(1 + 10)
    expect(cross.getByRole('button', { name: 'Show fewer' })).toHaveAttribute('aria-expanded', 'true')
  })

  it('a card without results says so, the others still show', async () => {
    await openPage({ ...FULL, cross_sell: null, forecast: null, reorder: null })
    expect(within(await screen.findByRole('region', { name: CROSS_SELL })).getByText('No results from this model yet.')).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: CROSS_SELL })).queryByRole('textbox')).not.toBeInTheDocument()
    expect(card('Sales forecast').getByText('No results from this model yet.')).toBeInTheDocument()
    expect(card(REORDER).getByText('No results from this model yet.')).toBeInTheDocument()
    expect(card('Customers at risk').getByRole('table')).toBeInTheDocument()
  })

  it('cross-sell without its backtest table: the numbers and rules, no backtest line', async () => {
    await openPage({ ...FULL, cross_sell: { ...FULL.cross_sell!, backtest: null } })
    const cross = within(await screen.findByRole('region', { name: CROSS_SELL }))
    expect(cross.getByRole('table', { name: 'Strongest cross-sell suggestions' })).toBeInTheDocument()
    expect(cross.queryByText(/Hit Rate@5/)).not.toBeInTheDocument()
  })

  it('the product-code lookup shows that product\'s top 5 from /api/insights?cross_sell=<code>', async () => {
    const fetch = fakeFetch({
      '/api/insights': { body: FULL },
      '/api/insights?cross_sell=FG00006': { body: LOOKUP },
      '/api/insights?cross_sell=FG09999': { body: { product_code: 'FG09999', product: { product_code: 'FG09999', product_description: 'Old item', product_category: null }, suggestions: [], error: null } },
      '/api/insights?cross_sell=FG12345': { body: { product_code: 'FG12345', product: null, suggestions: [], error: null } },
      '/api/insights?cross_sell=FG55555': { body: { product_code: 'FG55555', product: null, suggestions: [], error: 'The cross-sell suggestions can\'t be read right now.' } },
    })
    renderAt('/ml-dashboard', <MlDashboard />)
    const cross = within(await screen.findByRole('region', { name: CROSS_SELL }))
    const box = cross.getByRole('textbox', { name: 'Product code' })
    const show = cross.getByRole('button', { name: 'Show suggestions' })
    expect(show).toBeDisabled()                                    // nothing typed yet

    fireEvent.change(box, { target: { value: ' fg00006 ' } })
    fireEvent.click(show)
    const top = await cross.findByRole('table', { name: 'Top 2 suggestions for FG00006' })
    expect(fetch).toHaveBeenCalledWith('/api/insights?cross_sell=FG00006', expect.objectContaining({ method: 'GET' }))
    const rows = within(top).getAllByRole('row')
    expect(rows[0]).toHaveTextContent('#Suggested productInvoicesConfidenceLiftStock')
    expect(rows[1]).toHaveTextContent('1Seal kit SK-20FG00020strong334.25%9.71×1,250')
    expect(rows[2]).toHaveTextContent('2FG02434weak40.51%3.1×0+40 on order')
    expect(within(rows[1]).getByText('33').closest('td')).toHaveAttribute('title', 'On 33 of the 777 invoices with this product')
    expect(within(top).getByText(/customers also bought/)).toHaveTextContent('With Gear pump GP-6 (FG00006), customers also bought:')

    fireEvent.change(box, { target: { value: 'FG09999' } })
    fireEvent.click(show)
    expect(await cross.findByText('No cross-sell suggestions for FG09999 (Old item).')).toBeInTheDocument()
    expect(cross.queryByRole('table', { name: /suggestions for FG00006/ })).not.toBeInTheDocument()

    fireEvent.change(box, { target: { value: 'FG12345' } })
    fireEvent.submit(box.closest('form')!)                          // Enter in the box
    expect(await cross.findByText('No product FG12345 found.')).toBeInTheDocument()

    fireEvent.change(box, { target: { value: 'FG55555' } })
    fireEvent.click(show)
    expect(await cross.findByRole('alert')).toHaveTextContent("The cross-sell suggestions can't be read right now.")
    // no AI call: only the page and the 4 lookups were read
    expect(fetch.mock.calls.filter(([url]) => url === CATEGORIES_URL)).toHaveLength(1)    // 19-Dec: once, for the tooltip
    expect(fetch.mock.calls.map(([url]) => url).filter((url) => url !== '/api/suggestions' && url !== CATEGORIES_URL)).toEqual(['/api/insights', '/api/insights?cross_sell=FG00006',
      '/api/insights?cross_sell=FG09999', '/api/insights?cross_sell=FG12345', '/api/insights?cross_sell=FG55555'])
  })

  it('a failed lookup shows the error box and the card stays', async () => {
    fakeFetch({ '/api/insights': { body: FULL }, '/api/insights?cross_sell=FG00006': { status: 503, body: { detail: 'MySQL is down.' } } })
    renderAt('/ml-dashboard', <MlDashboard />)
    const cross = within(await screen.findByRole('region', { name: CROSS_SELL }))
    fireEvent.change(cross.getByRole('textbox', { name: 'Product code' }), { target: { value: 'FG00006' } })
    fireEvent.click(cross.getByRole('button', { name: 'Show suggestions' }))
    expect(await cross.findByRole('alert')).toHaveTextContent('MySQL is down.')
    expect(cross.getByRole('table', { name: 'Strongest cross-sell suggestions' })).toBeInTheDocument()
  })

  it('the reorder plan without its model and use forecast: the plan, no model line, no month tiles', async () => {
    await openPage({ ...FULL, reorder: { ...FULL.reorder!, model: null, months: [] } })
    const reorder = within(await screen.findByRole('region', { name: REORDER }))
    expect(within(reorder.getByRole('list', { name: 'To reorder and the use forecast' })).getAllByRole('listitem')).toHaveLength(1)
    expect(reorder.getByRole('table', { name: 'Most urgent raw materials' })).toBeInTheDocument()
    expect(reorder.queryByText(/Use forecast model/)).not.toBeInTheDocument()
  })

  it('before the models have run: a calm note, no error, no cards', async () => {
    await openPage({ ready: false, run_at: null, data_to: null })
    expect(await screen.findByText('The ML results are not ready yet - an admin runs run_ml after each data load.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Sales forecast' })).not.toBeInTheDocument()
    expect(screen.queryByText(/Estimates by machine-learning models/)).not.toBeInTheDocument()
  })

  it('a failed call shows the error box', async () => {
    await openPage({ detail: 'The insights tables cannot be read.' }, 500)
    expect(await screen.findByRole('alert')).toHaveTextContent('The insights tables cannot be read.')
    expect(screen.queryByRole('region', { name: 'Sales forecast' })).not.toBeInTheDocument()
  })
})

describe('ML Dashboard in the app', () => {
  it('is in the menu (Intelligence, after the Knowledge graph) for a normal user, lit on its page, with its titles', async () => {
    expect(parseRoute('/ml-dashboard')).toEqual({ kind: 'mldashboard' })
    expect(parseRoute('/ml-dashboard/')).toEqual({ kind: 'mldashboard' })
    fakeFetch({ '/api/me': { body: ASHA }, '/api/insights': { body: FULL } })
    window.history.pushState(null, '', '/ml-dashboard')
    render(<App />)
    const link = await screen.findByRole('link', { name: 'ML Dashboard' }, { timeout: 4000 })
    expect(link).toHaveAttribute('href', '/ml-dashboard')
    expect(link).toHaveAttribute('aria-current', 'page')
    const group = screen.getByRole('group', { name: 'Intelligence' })
    // 09-Dec: no "ML Insights" any more - its chat is the Assistant's
    // 09-Dec: Machine Maintenance (Predictive Maintenance) after it
    // 14-Dec: Production after it
    expect(within(group).getAllByRole('link').map((a) => a.textContent)).toEqual(['Product Lifecycle', 'Knowledge graph', 'ML Dashboard', 'Machine Maintenance', 'Cost Estimator', 'Data Catalog'])   // 18-Dec: the client-facing menu (19-Dec: no Analytics)
    expect(screen.queryByRole('link', { name: 'ML Insights' })).not.toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('ML Dashboard · SS Manufacturing'))
    expect(screen.getByRole('heading', { level: 1, name: 'ML Dashboard' })).toBeInTheDocument()
    expect(await screen.findByRole('region', { name: REORDER })).toBeInTheDocument()
    // no question box on this page
    expect(screen.queryByLabelText('Your question')).not.toBeInTheDocument()
  })

  it("the top bar's New chat here starts a new Assistant chat (09-Dec)", async () => {
    fakeFetch({ '/api/me': { body: ASHA }, '/api/insights': { body: FULL }, '/api/chats': { body: { chats: [], removed: [] } } })
    window.history.pushState(null, '', '/ml-dashboard')
    render(<App />)
    await screen.findByRole('region', { name: REORDER }, { timeout: 4000 })
    const newChat = within(screen.getByRole('banner')).getByRole('link', { name: 'New chat' })
    expect(newChat).toHaveAttribute('href', '/new')
    fireEvent.click(newChat)
    expect(where()).toBe('/new')
    expect(await screen.findByRole('heading', { name: 'What would you like to know?' })).toBeInTheDocument()
    expect(screen.getByLabelText('Your question')).toHaveValue('')
  })

  it('"Ask about this" asks the card\'s question once, in a new Assistant chat; Back and a reload do not ask again (09-Dec)', async () => {
    const chat: ChatSummary = { id: 40, title: RISK, archived: false, created_at: '', created_text: '09 Dec 2026 10:00 AM',
                                updated_at: '', updated_text: '09 Dec, 10:00 AM', group: 'Today', questions: 1 }
    const answer: AnswerData = {
      id: 90, text: RISK, status: 'ok', answer: '12 customers are at high risk of stopping.', understood_as: '',
      backup_model: '', token_notice: '', time_steps: [], sql: '', sources: [], secs: 3, tries: 1, row_count: null,
      has_rows: false, rows_url: '', excel_url: '', created_at: '', created_text: '09 Dec 2026 10:00 AM', edited: false,
    }
    const stream = () => {
      const lines = [{ type: 'step', label: 'Ask again with the ML results' }, { type: 'done', chat, card: answer }]
        .map((event) => `${JSON.stringify(event)}\n`).join('')
      const body = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(new TextEncoder().encode(lines)); c.close() } })
      return { body, headers: { 'Content-Type': 'application/x-ndjson' } }
    }
    const fetch = fakeFetch({
      '/api/me': { body: ASHA }, '/api/insights': { body: FULL }, '/api/chats': { body: { chats: [], removed: [] } },
      '/api/ask/stream': stream, '/api/chats/40': { body: { chat, total: 1, earlier: 0, cards: [answer] } }, ...SUGGESTIONS,
    })
    window.history.pushState(null, '', '/ml-dashboard')
    const app = render(<App />)
    await screen.findByRole('region', { name: REORDER }, { timeout: 4000 })
    fireEvent.click(await card('Customers at risk').findByRole('button', { name: `Ask about this: ${RISK}` }))

    expect(await screen.findByText('12 customers are at high risk of stopping.')).toBeInTheDocument()
    await waitFor(() => expect(where()).toBe('/c/40'))
    // asked once, as an Assistant question: no "mode"
    expect(callsTo(fetch, '/api/ask/stream')).toEqual([{ question: RISK, chat_id: null }])

    // Back: the empty new-chat screen (its address lost ?ask=), nothing asked again
    window.history.back()
    await waitFor(() => expect(where()).toBe('/new'))
    expect(await screen.findByRole('heading', { name: 'What would you like to know?' })).toBeInTheDocument()
    // a reload of that address: nothing asked again either
    app.unmount()
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'What would you like to know?' }, { timeout: 4000 })).toBeInTheDocument()
    expect(callsTo(fetch, '/api/ask/stream')).toHaveLength(1)
  })
})

// 10-Dec: the ranges of the forecast - the target level and the observed coverage of the backtests as two separate
// values with their counts, per months ahead, the bounds beside each forecast, the wider 95 % range, the note that
// nothing is guaranteed; a sample that is too small shows counts and no percentage; an older run (interval null)
// makes no coverage claim; nothing is ever called a confidence
const cover = (level: string, measure: string, interval_pct: number, horizon: number, hits: number, tested: number,
  coverage_pct: number | null, tested_months = 12): InsightsCoverage =>
  ({ level, measure, interval_pct, horizon, hits, tested, tested_months, coverage_pct, enough: coverage_pct !== null })

const RANGES: InsightsForecast = {
  ...FULL.forecast!,
  months: [
    { ...FULL.forecast!.months[0], low_wide: 50_000_000, high_wide: 78_000_000 },
    { ...FULL.forecast!.months[1], low_wide: 50_500_000, high_wide: 81_000_000 },
    { ...FULL.forecast!.months[2], low_wide: 45_000_000, high_wide: 77_700_000 },
  ],
  products: [
    { ...FULL.forecast!.products[0], low_units_wide: 350, high_units_wide: 500, low: 8_000_000, high: 10_000_000 },
    { ...FULL.forecast!.products[1], low_units_wide: 330, high_units_wide: 490, low: 8_300_000, high: 10_400_000 },
    { ...FULL.forecast!.products[2], low_units_wide: 1000, high_units_wide: 1500, low: 2_200_000, high: 2_700_000 },
  ],
  customers: [
    { ...FULL.forecast!.customers![0], low_wide: 7_000_000, high_wide: 17_000_000 },
    { ...FULL.forecast!.customers![1], low_wide: 1_500_000, high_wide: 4_600_000 },
  ],
  interval: {
    target_pct: 80, wide_pct: 95, calibrated: true, tested_from: 'Nov 2025', tested_to: 'Oct 2026',
    coverage: [
      cover('TOTAL', 'INR', 80, 0, 41, 54, 75.9),
      cover('TOTAL', 'INR', 80, 1, 10, 12, 83.3),
      cover('TOTAL', 'INR', 80, 2, 9, 11, 81.8),
      cover('TOTAL', 'INR', 80, 6, 3, 4, null, 4),               // too few months tested
      cover('TOTAL', 'INR', 95, 0, 50, 54, 92.6),
      cover('TOTAL', 'INR', 95, 1, 12, 12, 100),
      cover('TOTAL', 'INR', 95, 6, 4, 4, null, 4),
      cover('PRODUCT', 'UNITS', 80, 0, 4100, 5000, 82),
      cover('PRODUCT', 'UNITS', 95, 0, 4700, 5000, 94),
      cover('CUSTOMER', 'INR', 80, 0, 7, 9, null),               // too few customer-months
    ],
  },
}
const WITH_RANGES: InsightsData = { ...FULL, forecast: RANGES }
const BACKTESTS = 'How the ranges did in past backtests'

describe('ML Dashboard: the ranges of the forecast and how they did in backtests', () => {
  it('writes the observed coverage with its counts, and no percentage for a small sample', () => {
    const total = coverageRow(RANGES.interval, 'TOTAL', 'INR', 80)!
    expect(coverageCounts(total)).toBe('covered 41 of 54 tested forecasts')
    expect(coverageText(total)).toBe('about 76% - covered 41 of 54 tested forecasts')
    const small = coverageRow(RANGES.interval, 'TOTAL', 'INR', 80, 6)!
    expect(coverageText(small)).toBe('covered 3 of 4 tested forecasts - too few to give a percentage')
    expect(coverageText(small)).not.toContain('%')
    // enough false wins, even if a percentage came along
    expect(coverageText({ ...small, coverage_pct: 75 })).not.toContain('%')
    expect(coverageText(cover('TOTAL', 'INR', 80, 3, 1, 1, null))).toBe('covered 1 of 1 tested forecast - too few to give a percentage')
    expect(coverageText(coverageRow(RANGES.interval, 'PRODUCT', 'UNITS', 80))).toBe('about 82% - covered 4,100 of 5,000 tested product-months')
    expect(coverageText(undefined)).toBe('not tested in this run')
    expect(rangeNames(RANGES)).toEqual({ main: '80% range', wide: '95% range (wider)' })
    expect(rangeNames(FULL.forecast!)).toEqual({ main: 'Estimated range', wide: null })
  })

  it('shows the target level and the observed coverage as two separate values, with the counts', async () => {
    await openPage(WITH_RANGES)
    const forecast = within(await screen.findByRole('region', { name: 'Sales forecast' }))
    const block = forecast.getByRole('group', { name: BACKTESTS })
    const target = block.querySelector('[data-range-value="target"]')!
    const observed = block.querySelector('[data-range-value="observed"]')!
    expect(target).toHaveTextContent('Target level of the range80%')
    expect(target).toHaveTextContent('A design target, not a measured result.')
    expect(observed).toHaveTextContent('Observed in backtestsabout 76%')
    expect(observed).toHaveTextContent('The 80% range covered 41 of 54 tested forecasts, Nov 2025 to Oct 2026.')
    expect(target).not.toHaveTextContent('76%')
    expect(observed).not.toHaveTextContent('about 80%')
    // the wider range: labelled as wider, with its own target and observed values
    expect(block.querySelector('[data-range-wide]')).toHaveTextContent(
      'Wider range - target level 95%, observed in backtests: about 93% - covered 50 of 54 tested forecasts.')
    // the product and customer ranges; too few customer-months: counts, no percentage
    const levels = within(block).getByRole('list', { name: 'Observed coverage of the product and customer ranges' })
    const [product, customer] = within(levels).getAllByRole('listitem')
    expect(product).toHaveTextContent('Product forecasts (units), 80% range: about 82% - covered 4,100 of 5,000 tested product-months; '
      + '95% range (wider): about 94% - covered 4,700 of 5,000 tested product-months')
    expect(customer).toHaveTextContent('Customer forecasts (INR), 80% range: covered 7 of 9 tested customer-months - too few to give a percentage')
    // never guaranteed
    expect(block.querySelector('[data-range-note]')).toHaveTextContent(
      'These figures come from past backtests. Future coverage is only estimated from them - it is never guaranteed, '
      + 'and the target level (80%) is not the chance that any one month lands inside its range. '
      + 'The ranges were calibrated on past backtest errors.')
    // the MAPE stays, as the point forecast's error - apart from the coverage
    expect(forecast.getByText('Point forecast backtest error: about 8.4% (MAPE) on the last 6 months, company total')).toBeInTheDocument()
    expect(forecast.getByText(/It is a different measure from how often the range held them\./)).toBeInTheDocument()
    expect(within(block).queryByText(/MAPE/)).toBeNull()
  })

  it('shows the coverage per months ahead; too few tested months give counts and no percentage', async () => {
    await openPage(WITH_RANGES)
    const table = within(await screen.findByRole('table', { name: 'Observed coverage by months ahead' }))
    const rows = table.getAllByRole('row')
    expect(rows.map((r) => r.textContent)).toEqual([
      'Months ahead80% range: observed95% range (wider): observed',
      '1 month aheadabout 83% (10 of 12 forecasts)about 100% (12 of 12 forecasts)',
      '2 months aheadabout 82% (9 of 11 forecasts)not tested',
      '6 months ahead3 of 4 forecasts - too few for a percentage4 of 4 forecasts - too few for a percentage',
    ])
    expect(rows[3].textContent).not.toContain('%')
  })

  it('shows the lower and upper bound beside each forecast, and the 95% range as the wider one', async () => {
    const months = [...RANGES.months, { month: 'Feb 2027', period_start: '2027-01-21', period_end: '2027-02-20',
      forecast: 60_000_000, low: 50_000_000, high: 70_000_000, low_wide: 44_000_000, high_wide: 76_000_000 }]
    await openPage({ ...FULL, forecast: { ...RANGES, months } })
    const forecast = within(await screen.findByRole('region', { name: 'Sales forecast' }))
    const best = forecast.getByRole('list', { name: 'Forecast summary' }).querySelector('[data-kpi="best"]')!
    expect(best).toHaveTextContent('INR 6.51 Cr80% range: 5.60 – 7.45 Cr95% range (wider): 5.05 – 8.10 Cr')
    // all the months
    fireEvent.click(forecast.getByRole('button', { name: 'Show all 4 forecast months' }))
    const all = within(forecast.getByRole('table', { name: 'All forecast months' })).getAllByRole('row')
    expect(all[0]).toHaveTextContent('Sales monthDatesForecast80% range (low – high)95% range (wider) (low – high)')
    expect(all[1]).toHaveTextContent('INR 6.36 Cr5.50 – 7.20 Cr5.00 – 7.80 Cr')
    // the products: units, their two ranges, the INR and its range
    fireEvent.click(forecast.getByRole('button', { name: 'Show the top 2 product forecasts' }))
    const products = within(forecast.getByRole('table', { name: 'Top product forecasts' })).getAllByRole('row')
    expect(products[1]).toHaveTextContent('1,250 units80%: 1,100 – 1,40095% (wider): 1,000 – 1,500INR 24.6 L (80%: 22 L – 27 L)')
    expect(forecast.getAllByText('Under each forecast: the lower and upper bound of its 80% range, then of the wider 95% range.')).toHaveLength(1)
    // the customers
    fireEvent.click(forecast.getByRole('button', { name: 'Show the top 2 customer forecasts' }))
    const customers = within(forecast.getByRole('table', { name: 'Top customer forecasts' })).getAllByRole('row')
    expect(customers[1]).toHaveTextContent('INR 1.2 Cr80%: 90 L – 1.5 Cr95% (wider): 70 L – 1.7 Cr')
    expect(screen.getByRole('img', { name: /Nov 2026 INR 6.36 Cr \(80% range 5.50 to 7.20 Cr, 95% range \(wider\) 5.00 to 7.80 Cr\)/ })).toBeInTheDocument()
  })

  it('draws the wider range as a second, lighter band behind the 80% one', () => {
    const option = forecastOption(RANGES, readColours('light'), false, false) as Option
    const byName = (name: string) => option.series.find((s: Option) => s.name === name)
    expect(option.series.map((s: Option) => s.name)).toEqual(['Low (wider)', '95% range (wider)', 'Low', '80% range', 'Actual', 'Forecast',
      '12-month average'])
    expect(option.legend.data.map((d: Option) => d.name)).toEqual(['Actual', 'Forecast', '80% range', '95% range (wider)', '12-month average'])
    expect(byName('Low (wider)').stack).toBe('wide')
    expect(byName('Low (wider)').data.slice(12)).toEqual([50_000_000, 50_500_000, 45_000_000])
    expect(byName('95% range (wider)').stack).toBe('wide')
    expect(byName('95% range (wider)').data.slice(11)).toEqual([0, 28_000_000, 30_500_000, 32_700_000])
    expect(byName('80% range').stack).toBe('band')
    expect(byName('80% range').data.slice(12)).toEqual([17_000_000, 18_500_000, 19_600_000])
    expect(byName('95% range (wider)').areaStyle.color).not.toBe(byName('80% range').areaStyle.color)
    const tip = option.tooltip.formatter([{ dataIndex: 12 }])
    expect(tip).toContain('80% range')
    expect(tip).toContain('5.5 Cr – 7.2 Cr')
    expect(tip).toContain('95% range (wider)')
    expect(tip).toContain('5 Cr – 7.8 Cr')
    // a month without its wider ends, or a run without the wider level: one band only
    const oneMissing = { ...RANGES, months: [{ ...RANGES.months[0], low_wide: null }, ...RANGES.months.slice(1)] }
    expect(forecastSeries(oneMissing).bandWide).toBeNull()
    expect(rangeNames({ ...RANGES, interval: { ...RANGES.interval!, wide_pct: null } })).toEqual({ main: '80% range', wide: null })
  })

  it('a run without the wider range shows the 80% range and its coverage only', async () => {
    const interval = { ...RANGES.interval!, wide_pct: null, calibrated: false }
    await openPage({ ...FULL, forecast: { ...FULL.forecast!, interval } })
    const forecast = within(await screen.findByRole('region', { name: 'Sales forecast' }))
    const block = forecast.getByRole('group', { name: BACKTESTS })
    expect(block.querySelector('[data-range-value="observed"]')).toHaveTextContent('about 76%')
    expect(block.querySelector('[data-range-wide]')).toBeNull()
    expect(block).not.toHaveTextContent('95%')
    expect(block).not.toHaveTextContent('calibrated')
    expect(within(block).getAllByRole('columnheader').map((th) => th.textContent)).toEqual(['Months ahead', '80% range: observed'])
    expect(forecast.getByRole('list', { name: 'Forecast summary' })).not.toHaveTextContent('wider')
  })

  it('too few tested months in all: the counts, and no percentage as the observed value', async () => {
    const interval = { ...RANGES.interval!, wide_pct: null, coverage: [cover('TOTAL', 'INR', 80, 0, 3, 4, null, 4)] }
    await openPage({ ...FULL, forecast: { ...FULL.forecast!, interval } })
    const block = within(await screen.findByRole('region', { name: 'Sales forecast' })).getByRole('group', { name: BACKTESTS })
    const observed = block.querySelector('[data-range-value="observed"]')!
    expect(observed).toHaveTextContent('Observed in backtestsToo few to say')
    expect(observed).toHaveTextContent('The 80% range covered 3 of 4 tested forecasts, Nov 2025 to Oct 2026 - too few to give a percentage.')
    expect(observed).not.toHaveTextContent('75%')
    expect(within(block).queryByRole('table')).toBeNull()                    // no months-ahead rows in this run
    expect(block.querySelector('[data-range-value="target"]')).toHaveTextContent('80%')
  })

  it('an older ML run (interval null) makes no coverage claim', async () => {
    await openPage({ ...FULL, forecast: { ...RANGES, interval: null } })
    const forecast = within(await screen.findByRole('region', { name: 'Sales forecast' }))
    expect(forecast.queryByRole('group', { name: BACKTESTS })).toBeNull()
    const card = screen.getByRole('region', { name: 'Sales forecast' })
    expect(card).not.toHaveTextContent(/covered|Observed|Target level|80%|95%|wider/)
    expect(card.querySelector('[data-range-note]')).toHaveTextContent(
      "The low – high range of each forecast is the model's estimate, not a guarantee. This run has not yet measured how often such ranges held the actual sales.")
    const best = forecast.getByRole('list', { name: 'Forecast summary' }).querySelector('[data-kpi="best"]')!
    expect(best).toHaveTextContent('INR 6.51 CrEstimated range: 5.60 – 7.45 Cr')
    expect(forecast.getByText('Point forecast backtest error: about 8.4% (MAPE) on the last 6 months, company total')).toBeInTheDocument()
  })

  it('never calls anything a confidence, and promises no range', async () => {
    for (const body of [WITH_RANGES, FULL]) {
      await openPage(body)
      const card = await screen.findByRole('region', { name: 'Sales forecast' })
      const forecast = within(card)
      for (const name of [/Show the top 2 product forecasts/, /Show the top 2 customer forecasts/]) fireEvent.click(forecast.getByRole('button', { name }))
      expect(card.textContent).not.toMatch(/confidence score|exact confidence|confidence/i)
      expect(card.textContent).not.toMatch(/likely|model accuracy/i)
      expect(card.querySelector('[role="img"]')?.getAttribute('aria-label') ?? '').not.toMatch(/confidence|likely/i)
      cleanup()
    }
    for (const fc of [RANGES, FULL.forecast!]) {
      const option = forecastOption(fc, readColours('light'), false, false) as Option
      expect(JSON.stringify(option) + option.tooltip.formatter([{ dataIndex: 12 }])).not.toMatch(/confidence|likely/i)
    }
  })
})

// 18-Nov: the forecast goes 12 sales months ahead - all 12 in a table behind a button (19-Dec: the KPI row replaces
// the 3 month tiles; the "next" KPI adds up the first 6 months only)
describe('ML Dashboard: a 12-month forecast', () => {
  it('shows the KPI row and all 12 months in the table', async () => {
    const names = ['Nov 2026', 'Dec 2026', 'Jan 2027', 'Feb 2027', 'Mar 2027', 'Apr 2027', 'May 2027', 'Jun 2027',
      'Jul 2027', 'Aug 2027', 'Sep 2027', 'Oct 2027']
    const months = names.map((month, i) => ({
      month, period_start: '2026-10-21', period_end: '2026-11-20',
      forecast: 50_000_000 + i * 1_000_000, low: 45_000_000 + i * 500_000, high: 55_000_000 + i * 1_500_000,
    }))
    await openPage({ ...FULL, forecast: { ...FULL.forecast!, months } })

    const tiles = await screen.findByRole('list', { name: 'Forecast summary' })
    expect(within(tiles).getAllByRole('listitem')).toHaveLength(4)
    // the first 6 forecast months (50 + 51 + ... + 55 = 315 M) against the last 6 actual months (56 + ... + 61 = 351 M)
    expect(tiles.querySelector('[data-kpi="next"]')).toHaveTextContent('Next 6 months (forecast)INR 31.50 Cr-10.3% vs last 6 months actual')
    expect(tiles.querySelector('[data-kpi="best"]')).toHaveTextContent('Oct 2027')
    expect(tiles.querySelector('[data-kpi="weakest"]')).toHaveTextContent('Nov 2026')
    fireEvent.click(screen.getByRole('button', { name: /Show all 12 forecast months/ }))
    const rows = document.querySelectorAll('[data-all-month]')
    expect(rows).toHaveLength(12)
    expect(rows[11]).toHaveTextContent('Oct 2027')
  })

  it('3 months: the table of all months has the 3 (19-Dec: their dates and ranges are no longer on tiles)', async () => {
    await openPage()
    await screen.findByRole('list', { name: 'Forecast summary' })
    fireEvent.click(screen.getByRole('button', { name: 'Show all 3 forecast months' }))
    const rows = document.querySelectorAll('[data-all-month]')
    expect(rows).toHaveLength(3)
    expect(rows[0]).toHaveTextContent('Nov 202621-Oct-2026 to 20-Nov-2026INR 6.36 Cr5.50 – 7.20 Cr')
  })
})

// 19-Dec: the Sales forecast card - the KPI row above the chart, the Last year line, the 12-month average, the
// Data to / Today lines, the value labels and the tooltip with the top categories (read once from
// /api/insights?forecast_categories=1, no AI call); a month without its last year is a gap, never 0
const LAST_YEAR: InsightsData = {
  ...FULL,
  forecast: {
    ...FULL.forecast!,
    history: FULL.forecast!.history.map((h, i) => ({ ...h, last_year: i < 2 ? null : 45_000_000 + i * 1_000_000 })),
    months: FULL.forecast!.months.map((m, i) => ({ ...m, last_year: [55_000_000, 56_000_000, null][i] })),
  },
}
const FORECAST_CATEGORIES = {
  months: [{ sales_month: 'Nov 2026', top: [{ category: 'Gear pumps', forecast_inr: 21_000_000 },
    { category: 'Hydraulic motors', forecast_inr: 15_000_000 }, { category: 'Seal kits', forecast_inr: 9_000_000 },
  ], not_classified: 2_000_000, products_inr: 47_000_000 }],
  error: null,
}

async function forecastChart() {
  await waitFor(() => expect(charts.some((c) => c.option?.series?.some((s: Option) => s.name === 'Forecast'))).toBe(true))
  return charts.find((c) => c.option?.series?.some((s: Option) => s.name === 'Forecast'))!
}

describe('ML Dashboard: the Sales forecast card (19-Dec)', () => {
  it('shows the KPI row: the next months against the last actual ones, the last actual month, the best and the weakest month', async () => {
    await openPage()
    const kpis = await screen.findByRole('list', { name: 'Forecast summary' })
    const tiles = within(kpis).getAllByRole('listitem')
    expect(tiles.map((t) => t.getAttribute('data-kpi'))).toEqual(['next', 'last-month', 'best', 'weakest'])
    // 3 forecast months (63.65 + 65.1 + 61 M) against the last 3 actual months (59 + 60 + 61 M): +5.4 %
    expect(tiles[0]).toHaveTextContent('Next 3 months (forecast)INR 18.97 Cr+5.4% vs last 3 months actualLast 3 months actual: INR 18.00 Cr')
    expect(tiles[1]).toHaveTextContent('Last actual month · Oct 2026INR 6.10 Cr+1.7% vs Sep 2026')
    expect(tiles[2]).toHaveTextContent('Best forecast month · Dec 2026INR 6.51 Cr')
    expect(tiles[3]).toHaveTextContent('Weakest forecast month · Jan 2027INR 6.10 CrEstimated range: 5.12 – 7.08 Cr21-Dec-2026 to 20-Jan-2027')
    // a rise is green with an arrow, the sign is in the text (never colour alone)
    expect(tiles[0].querySelector('.text-success')).toHaveTextContent('+5.4%')
    // the 3 month tiles are gone (their numbers are in the chart and the table) - no number twice on tiles
    expect(screen.queryByRole('list', { name: 'The next 3 sales months' })).toBeNull()
    expect(kpis).not.toHaveTextContent('INR 6.36 Cr')                       // the first month is only in the chart / table
    // the screen-reader sentence has the KPIs too
    expect(screen.getByRole('img', { name: /Next 3 months INR 18\.97 Cr against INR 18\.00 Cr in the last 3 actual months \(\+5\.4%\)\./ })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Last actual month Oct 2026 INR 6\.10 Cr \(\+1\.7% vs Sep 2026\)\. Best forecast month Dec 2026 INR 6\.51 Cr, weakest Jan 2027 INR 6\.10 Cr\./ })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /12-month average of the actual sales INR 5\.55 Cr \(dashed line\)\./ })).toBeInTheDocument()
  })

  it('a fall is red with its arrow', async () => {
    const months = FULL.forecast!.months.map((m) => ({ ...m, forecast: 40_000_000 }))
    await openPage({ ...FULL, forecast: { ...FULL.forecast!, months } })
    const next = (await screen.findByRole('list', { name: 'Forecast summary' })).querySelector('[data-kpi="next"]')!
    expect(next.querySelector('.text-destructive')).toHaveTextContent('-33.3%')
    // all months alike: best and weakest are the first and the last of them
    expect(screen.getByRole('list', { name: 'Forecast summary' }).querySelector('[data-kpi="weakest"]')).toHaveTextContent('Jan 2027')
  })

  it('draws the Last year line (a gap where the month is not in the data), the average, the Data to line and the labels', async () => {
    await openPage(LAST_YEAR)
    const option = (await forecastChart()).option as Option
    const byName = (name: string) => option.series.find((s: Option) => s.name === name)
    expect(option.series.map((s: Option) => s.name)).toEqual(['Low', 'Estimated range', 'Actual', 'Forecast', 'Last year', '12-month average'])
    expect(byName('Last year').data.slice(0, 3)).toEqual([null, null, 47_000_000])
    expect(byName('Last year').data.slice(12)).toEqual([55_000_000, 56_000_000, null])     // never 0 for a missing month
    expect(option.legend.data.map((d: Option) => d.name)).toContain('Last year')
    expect(option.legend.formatter('12-month average')).toBe('12-month average 5.55 Cr')
    // the line where the actual data ends, with the data date of the reply
    const marks = byName('Forecast').markLine.data
    expect(marks[0]).toMatchObject({ name: 'Data ends', xAxis: 'Oct 2026' })
    expect(marks[0].label.formatter).toBe('Data to 31-Oct')
    // labels: the latest actual month and the forecast months
    expect(byName('Actual').label.formatter({ dataIndex: 11, value: 61_000_000 })).toBe('6.1 Cr')
    expect(byName('Forecast').label.formatter({ dataIndex: 12, value: 63_648_019 })).toBe('6.36 Cr')
    // the table of all months gets the last-year column; a missing month shows '-'
    fireEvent.click(screen.getByRole('button', { name: 'Show all 3 forecast months' }))
    const cells = [...document.querySelectorAll('[data-last-year]')].map((c) => c.textContent)
    expect(cells).toEqual(['INR 5.50 Cr', 'INR 5.60 Cr', '-'])
    expect(screen.getByRole('img', { name: /A faint line shows the same months one year earlier\./ })).toBeInTheDocument()
  })

  it('the tooltip of a forecast month has its top 3 categories, read once from /api/insights?forecast_categories=1', async () => {
    const fetch = fakeFetch({ '/api/insights': { body: LAST_YEAR }, [CATEGORIES_URL]: { body: FORECAST_CATEGORIES }, ...SUGGESTIONS })
    renderAt('/ml-dashboard', <MlDashboard />)
    await screen.findByRole('region', { name: 'Sales forecast' })
    await waitFor(() => expect(charts.some((c) => String(c.option?.tooltip?.formatter?.([{ dataIndex: 12 }]) ?? '').includes('Gear pumps'))).toBe(true))
    const option = charts.find((c) => String(c.option?.tooltip?.formatter?.([{ dataIndex: 12 }]) ?? '').includes('Gear pumps'))!.option as Option
    const forecastTip = option.tooltip.formatter([{ dataIndex: 12 }]) as string
    expect(forecastTip).toContain('INR 6.36 Cr')
    expect(forecastTip).toContain('vs Oct 2026 (actual)')
    expect(forecastTip).toContain('+4.3%')                                                    // vs the last actual 61 M
    expect(forecastTip).toContain('+15.7%')                                                   // vs 55 M last year
    expect(forecastTip).toContain('Estimated range')
    expect(forecastTip).toContain('Top product categories (forecast)')
    for (const name of ['Gear pumps', 'Hydraulic motors', 'Seal kits']) expect(forecastTip).toContain(name)
    // an actual month: the actual and its two changes, no categories, no range
    const actualTip = option.tooltip.formatter([{ dataIndex: 11 }]) as string
    expect(actualTip).toContain('INR 6.1 Cr')
    expect(actualTip).toContain('vs Sep 2026')
    expect(actualTip).toContain('+8.9%')                                                      // 61 M vs 56 M last year
    expect(actualTip).not.toContain('Top product categories')
    expect(actualTip).not.toContain('range')
    // a month whose last year is not in the data
    expect(option.tooltip.formatter([{ dataIndex: 0 }])).toContain('not in the data')
    expect(fetch.mock.calls.filter(([url]) => url === CATEGORIES_URL)).toHaveLength(1)
  })

  it('a failed category read: the tooltip has no category lines, the card stays', async () => {
    fakeFetch({ '/api/insights': { body: FULL }, [CATEGORIES_URL]: { status: 500, body: { detail: 'no' } }, ...SUGGESTIONS })
    renderAt('/ml-dashboard', <MlDashboard />)
    const option = (await forecastChart()).option as Option
    await screen.findByRole('list', { name: 'Forecast summary' })
    expect(option.tooltip.formatter([{ dataIndex: 12 }])).not.toContain('Top product categories')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(document.body.textContent).not.toMatch(/demo|simulated|synthetic/i)
  })
})
