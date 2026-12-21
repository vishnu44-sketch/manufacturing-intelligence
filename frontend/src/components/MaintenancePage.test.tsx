// Machine Health (/maintenance, every user) - 09-Dec: Predictive Maintenance. The note on every view (18-Dec owner
// rule: no demo / simulated / synthetic word anywhere on the page), the model card (accuracy, false alarms, caught / missed per fault type), the
// machine -> runs -> run flow and the product way in (the SAP item code), the run's charts (flagged spans, event and
// selected-reading lines), the reading selector's result in plain words against the simulated condition, the note
// before the ML step has run, and the red boxes when a call fails. 10-Dec: all 5 conditions (normal, tool wear, heat
// dissipation, power, overstrain) - the model card, the run filter with its counts, the per-type badges, the chart
// shading colours and their legend. ECharts and fetch are fakes.
// 15-Dec: the Isolation Forest (test/maintenanceReplies.ts): the two models side by side with the key message, the
// machines' counts by status, the 4 limits (the alarm-level table, the review loop, the plant-data panel), the alarms
// tab with its filters and the review POST, the run's unusual readings / alarm stretches / alarms - and an older reply
// without any of the new keys (the page as before).
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { readColours } from '../charts/chartOption'
import { READING_CHARTS, faultColour, readingOption } from '../charts/maintenanceOption'
import type { MaintenanceOverview, MaintenanceReading, MaintenanceRun, MaintenanceRunDetail } from '../maintenanceTypes'
import { parseRoute } from '../router'
import { charts } from '../test/fakeEcharts'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import {
  ALARMS_ALL, ALARMS_OPEN, ALARMS_REVIEWED, ANOMALY_DETAIL, ANOMALY_RUN, OPEN_ALARM, withAnomaly,
} from '../test/maintenanceReplies'
import {
  CONDITIONS, FAULT_TYPES, alarmSpans, conditionText, deviationText, faultName, flaggedSpans, flaggedTypesText, hasAnomaly,
  maintenancePath, nearestReading, periodText, powerKw, probabilityText, resultText, reviewText, runShows, shareText,
  statusText, strainOf, verdictOf,
} from './maintenanceData'
import MaintenancePage from './MaintenancePage'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

afterEach(() => {
  charts.length = 0
})

type Option = Record<string, any>

const OVERVIEW: MaintenanceOverview = {
  ready: true,
  simulated: true,
  run_at: '2026-12-09T10:30:00',
  machines: [
    { machine_id: 'MC01', machine_name: 'CNC Lathe 1', machine_type: 'CNC lathe', runs: 6, flagged_runs: 2, last_run_end: '2026-10-30T16:00:00' },
    { machine_id: 'MC02', machine_name: 'Milling Centre 2', machine_type: 'Milling', runs: 4, flagged_runs: 0, last_run_end: '2026-10-29T14:00:00' },
  ],
  products: [
    { product_code: 'FG01484', product_description: 'Gear pump GP-120', runs: 3 },
    { product_code: 'FG00006', product_description: 'Hydraulic motor HM-346-1B', runs: 2 },
  ],
  model: {
    model: 'Random forest', test_runs: 4, accuracy_pct: 93.5, false_flag_pct: 2.1,
    faults: [
      { failure_type: 'Tool Wear Failure', caught: 42, missed: 8, recall_pct: 84 },
      { failure_type: 'Heat Dissipation Failure', caught: 30, missed: 5, recall_pct: 85.7 },
      { failure_type: 'Power Failure', caught: 12, missed: 4, recall_pct: 75 },
      { failure_type: 'Overstrain Failure', caught: 17, missed: 0, recall_pct: 100 },
    ],
  },
  error: null,
}

const RUN: MaintenanceRun = {
  run_id: 'R0001', machine_id: 'MC01', machine_name: 'CNC Lathe 1', product_code: 'FG01484', product_description: 'Gear pump GP-120',
  run_start: '2026-10-30T08:00:00', run_end: '2026-10-30T16:00:00', readings: 6, flagged_readings: 2,
  first_flag_time: '2026-10-30T09:30:00', max_fault_probability: 0.91, in_test: true,
  flagged_types: [{ failure_type: 'Tool Wear Failure', readings: 1 }, { failure_type: 'Heat Dissipation Failure', readings: 1 }],
}
const RUN2: MaintenanceRun = { ...RUN, run_id: 'R0002', in_test: false, flagged_readings: 0, first_flag_time: null, flagged_types: [] }
const RUN3: MaintenanceRun = {
  ...RUN, run_id: 'R0003', in_test: false, flagged_readings: 7,
  flagged_types: [{ failure_type: 'Power Failure', readings: 4 }, { failure_type: 'Overstrain Failure', readings: 3 }],
}

const reading = (i: number, predicted: string, actual: string, p: number, wear: number): MaintenanceReading => ({
  reading_id: 1000 + i, reading_time: `2026-10-30T${String(8 + Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}:00`,
  air_temp_k: 298.1 + i * 0.1, process_temp_k: 308.6 + i * 0.2, rotational_speed_rpm: 1500 + i, torque_nm: 40 + i,
  tool_wear_min: wear, predicted_failure_type: predicted, fault_probability: p, actual_failure_type: actual,
})

const DETAIL: MaintenanceRunDetail = {
  run: RUN,
  readings: [
    reading(0, 'No Failure', 'No Failure', 0.02, 10),
    reading(1, 'No Failure', 'No Failure', 0.05, 60),
    reading(2, 'No Failure', 'No Failure', 0.12, 120),
    reading(3, 'Tool Wear Failure', 'Tool Wear Failure', 0.91, 210), // caught
    reading(4, 'No Failure', 'Tool Wear Failure', 0.4, 230), // missed
    reading(5, 'Heat Dissipation Failure', 'No Failure', 0.66, 5), // a false alarm
  ],
  events: [{ event_id: 1, event_time: '2026-10-30T10:29:00', event_type: 'Tool replacement', outcome: 'Return to normal operation' }],
  error: null,
}

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/maintenance': { body: OVERVIEW },
  '/api/maintenance/runs?machine=MC01': { body: { runs: [RUN, RUN2, RUN3], error: null } },
  '/api/maintenance/runs?product=FG01484': { body: { runs: [RUN], error: null } },
  '/api/maintenance/run?id=R0001': { body: DETAIL },
}

const where = () => window.location.pathname + window.location.search

/** The whole app at an address (the page's own links change the address and so the view). */
function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

const banner = () => screen.getByRole('note', { name: 'About this page' })

// 18-Dec owner rule: no demo / simulated / synthetic word on the page
const DEMO_WORDS = /\b(demo|simulated|simulation|synthetic)\b/i

/** Every word on the page a person can see or hear: the text, the labels and the tooltips. */
function pageWords(): string {
  const attrs = [...document.querySelectorAll('[aria-label], [title]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}
const selectedReading = () => within(screen.getByRole('region', { name: 'Selected reading' }))

describe('Machine Health: the helpers', () => {
  it('writes the model result and the condition in plain words, and judges caught / missed', () => {
    expect(resultText('No Failure')).toBe('Consistent with normal operation')
    expect(resultText('Tool Wear Failure')).toBe('Possible tool wear issue')
    expect(resultText('Heat Dissipation Failure')).toBe('Possible heat dissipation issue')
    expect(conditionText('No Failure')).toBe('Normal operation')
    expect(conditionText('Heat Dissipation Failure')).toBe('Heat dissipation failure')
    expect(verdictOf(DETAIL.readings[0])).toBe('normal')
    expect(verdictOf(DETAIL.readings[3])).toBe('caught')
    expect(verdictOf(DETAIL.readings[4])).toBe('missed')
    expect(verdictOf(DETAIL.readings[5])).toBe('false-alarm')
    expect(verdictOf({ predicted_failure_type: 'Tool Wear Failure', actual_failure_type: 'Heat Dissipation Failure' })).toBe('other-fault')
    expect(probabilityText(0.91)).toBe('91%')
    expect(probabilityText(0.004)).toBe('<1%')
    expect(probabilityText(87)).toBe('87%') // already a percent
  })

  it('finds the flagged spans, the reading nearest an event, the period and the addresses', () => {
    expect(flaggedSpans(DETAIL.readings)).toEqual([
      { from: 3, to: 3, type: 'Tool Wear Failure' }, { from: 5, to: 5, type: 'Heat Dissipation Failure' },
    ])
    expect(nearestReading(DETAIL.readings.map((r) => r.reading_time), '2026-10-30T10:29:00')).toBe(5)
    expect(periodText('2026-10-30T08:00:00', '2026-10-30T16:00:00')).toBe('30-Oct-2026, 8:00 AM – 4:00 PM')
    expect(periodText('2026-10-30T22:00:00', '2026-10-31T06:00:00')).toBe('30-Oct-2026, 10:00 PM – 31-Oct-2026, 6:00 AM')
    expect(maintenancePath()).toBe('/maintenance')
    expect(maintenancePath({ machine: 'MC01' })).toBe('/maintenance?machine=MC01')
    expect(maintenancePath({ product: 'FG01484' })).toBe('/maintenance?product=FG01484')
    expect(maintenancePath({ run: 'R0001', machine: 'MC01' })).toBe('/maintenance?run=R0001')
    expect(parseRoute('/maintenance')).toEqual({ kind: 'maintenance', machine: '', product: '', run: '' })
    expect(parseRoute('/maintenance/', '?machine=MC01')).toEqual({ kind: 'maintenance', machine: 'MC01', product: '', run: '' })
    expect(parseRoute('/maintenance', '?product=FG01484')).toEqual({ kind: 'maintenance', machine: '', product: 'FG01484', run: '' })
    expect(parseRoute('/maintenance', '?run=R0001')).toEqual({ kind: 'maintenance', machine: '', product: '', run: 'R0001' })
  })

  it('a chart shades the flagged spans and draws the event and the selected reading as lines', () => {
    const option = readingOption({
      chart: READING_CHARTS[0], readings: DETAIL.readings, events: DETAIL.events, selected: 2, colours: readColours('light'), narrow: false,
    }) as Option
    expect(option.series[0].data).toEqual([2, 5, 12, 91, 40, 66]) // the fault probability in %
    expect(option.series[0].markArea.data.map((a: Option[]) => [a[0].xAxis, a[1].xAxis, a[0].name]))
      .toEqual([[3, 4, 'Tool wear'], [4, 5, 'Heat dissipation']])
    expect(option.series[0].markLine.data.map((l: Option) => [l.xAxis, l.name]))
      .toEqual([[5, 'Tool replacement'], [2, 'Selected reading']])
    const temps = readingOption({
      chart: READING_CHARTS[1], readings: DETAIL.readings, events: [], selected: 0, colours: readColours('dark'), narrow: true,
    }) as Option
    expect(temps.series.map((s: Option) => s.name)).toEqual(['Air temperature', 'Process temperature'])
    expect(temps.yAxis.name).toBe('K')
  })
})

describe('Machine Health: the 5 conditions (10-Dec: power and overstrain added)', () => {
  it('names every condition, finds the runs that show one and computes the power and strain of a reading', () => {
    expect(CONDITIONS).toEqual(['No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure', 'Overstrain Failure'])
    expect(CONDITIONS.map(faultName)).toEqual(['Normal', 'Tool wear', 'Heat dissipation', 'Power', 'Overstrain'])
    expect(resultText('Power Failure')).toBe('Possible power issue')
    expect(resultText('Overstrain Failure')).toBe('Possible overstrain issue')
    expect(conditionText('Overstrain Failure')).toBe('Overstrain failure')
    expect(verdictOf({ predicted_failure_type: 'Power Failure', actual_failure_type: 'Power Failure' })).toBe('caught')
    expect(verdictOf({ predicted_failure_type: 'Overstrain Failure', actual_failure_type: 'Tool Wear Failure' })).toBe('other-fault')
    expect(runShows(RUN3, 'Power Failure')).toBe(true)
    expect(runShows(RUN3, 'Tool Wear Failure')).toBe(false)
    expect(runShows(RUN2, 'No Failure')).toBe(true)
    expect(runShows(RUN3, 'No Failure')).toBe(false)
    expect(flaggedTypesText(RUN3.flagged_types)).toBe('Power 4 · Overstrain 3')
    expect(flaggedTypesText([])).toBe('')
    // AI4I: power W = Nm x rad/s (outside 3.5 - 9 kW: a power failure); strain = tool wear min x Nm (above 11,000)
    expect(powerKw({ torque_nm: 50, rotational_speed_rpm: 1910 })).toBeCloseTo(10.0, 1)
    expect(strainOf({ tool_wear_min: 180, torque_nm: 65 })).toBe(11700)
  })

  it('each fault type has its own shade on the charts, named in the span', () => {
    for (const theme of ['light', 'dark'] as const) {
      const colours = readColours(theme)
      const shades = FAULT_TYPES.map((t) => faultColour(t, colours))
      expect(new Set(shades).size).toBe(4)
    }
    const readings = [
      reading(0, 'No Failure', 'No Failure', 0.02, 10),
      reading(1, 'Power Failure', 'Power Failure', 0.9, 20),
      reading(2, 'Power Failure', 'Power Failure', 0.95, 22),
      reading(3, 'No Failure', 'No Failure', 0.1, 24),
      reading(4, 'Overstrain Failure', 'Overstrain Failure', 0.88, 182),
      reading(5, 'No Failure', 'No Failure', 0.05, 2),
    ]
    const option = readingOption({
      chart: READING_CHARTS[0], readings, events: [], selected: -1, colours: readColours('light'), narrow: false,
    }) as Option
    expect(option.series[0].markArea.data.map((a: Option[]) => [a[0].xAxis, a[1].xAxis, a[0].name]))
      .toEqual([[1, 3, 'Power'], [4, 5, 'Overstrain']])
  })
})

describe('Machine Health: the start page', () => {
  it('shows the note on top and the model card in plain words', async () => {
    openApp('/maintenance')
    const model = await screen.findByRole('region', { name: 'The model' })
    expect(banner()).not.toHaveTextContent(DEMO_WORDS)
    expect(banner()).toHaveTextContent('does not forecast when a breakdown will happen')
    expect(model).toHaveTextContent('Checked on 4 whole runs held out of the training')
    expect(within(model).getByText('Random forest')).toBeInTheDocument()
    expect(model.querySelector('[data-model-accuracy]')).toHaveTextContent('93.5%')
    expect(model.querySelector('[data-model-false-flags]')).toHaveTextContent('2.1%of the normal readings flagged as a fault')
    const wear = model.querySelector('[data-fault="Tool Wear Failure"]') as HTMLElement
    expect(wear).toHaveTextContent('Tool wear')
    expect(wear).toHaveTextContent('84% caught')
    expect(wear).toHaveTextContent('Caught 42 of 50 fault readings · missed 8')
    expect(model.querySelector('[data-fault="Heat Dissipation Failure"]')).toHaveTextContent('85.7% caught')
    expect(model.querySelector('[data-fault="Power Failure"]')).toHaveTextContent('Power75% caught')
    expect(model.querySelector('[data-fault="Power Failure"]')).toHaveTextContent('Caught 12 of 16 fault readings · missed 4')
    expect(model.querySelector('[data-fault="Overstrain Failure"]')).toHaveTextContent('Overstrain100% caught')
    expect(model.querySelectorAll('[data-fault]')).toHaveLength(4)
    // the machines (as Browse cards) and the products
    const machines = screen.getByRole('list', { name: 'Machines' })
    expect(within(machines).getByRole('link', { name: /CNC Lathe 1/ })).toHaveAttribute('href', '/maintenance?machine=MC01')
    expect(within(machines).getByRole('link', { name: /CNC Lathe 1/ })).toHaveTextContent('2 flagged')
    expect(within(machines).getByRole('link', { name: /Milling Centre 2/ })).toHaveTextContent('None flagged')
    expect(screen.getByRole('list', { name: 'Products' })).toHaveTextContent('SAP code FG01484')
    // in the menu (Intelligence), lit, with its titles
    const link = screen.getByRole('link', { name: 'Machine Health' })
    expect(link).toHaveAttribute('href', '/maintenance')
    expect(link).toHaveAttribute('aria-current', 'page')
    await waitFor(() => expect(document.title).toBe('Machine Health · SS Manufacturing'))
    expect(screen.getByRole('heading', { level: 1, name: 'Machine Health' })).toBeInTheDocument()
  })

  it('machine -> its runs -> a run: the address follows, the note stays on every view', async () => {
    const fetch = openApp('/maintenance')
    fireEvent.click(await screen.findByRole('link', { name: /CNC Lathe 1/ }))
    expect(where()).toBe('/maintenance?machine=MC01')
    const runs = await screen.findByRole('list', { name: 'Runs' })
    expect(banner()).toBeInTheDocument()
    const first = within(runs).getByRole('link', { name: /Run R0001/ })
    expect(first).toHaveTextContent('Held-out test run')
    expect(first).toHaveTextContent('Gear pump GP-120')
    expect(first).toHaveTextContent('SAP code FG01484')
    expect(first).toHaveTextContent('30-Oct-2026, 8:00 AM – 4:00 PM')
    expect(first).toHaveTextContent('6 readings')
    expect(first).toHaveTextContent('2 flagged')
    expect(within(runs).getByRole('link', { name: /Run R0002/ })).not.toHaveTextContent('Held-out test run')
    expect(callsTo(fetch, '/api/maintenance/runs?machine=MC01', 'GET')).toHaveLength(1)
    // the flagged readings per fault type on the card
    expect(first.querySelector('[data-flag-type="Tool Wear Failure"]')).toHaveTextContent('Tool wear 1')
    expect(within(runs).getByRole('link', { name: /Run R0003/ }).querySelector('[data-flag-type="Power Failure"]'))
      .toHaveTextContent('Power 4')

    // the filter by the model's result: all 5 conditions with their runs, even a 0
    const filter = screen.getByRole('group', { name: "Show runs by the model's result" })
    const buttons = within(filter).getAllByRole('button')
    expect(buttons.map((b) => b.textContent)).toEqual([
      'All runs (3)', 'Normal (1)', 'Tool wear (1)', 'Heat dissipation (1)', 'Power (1)', 'Overstrain (1)'])
    expect(buttons[0]).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(within(filter).getByRole('button', { name: /^Power/ }))
    expect(within(filter).getByRole('button', { name: /^Power/ })).toHaveAttribute('aria-pressed', 'true')
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('link').map((a) => a.getAttribute('data-run'))).toEqual(['R0003'])
    fireEvent.click(within(filter).getByRole('button', { name: /^Normal/ }))
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('link').map((a) => a.getAttribute('data-run'))).toEqual(['R0002'])
    fireEvent.click(within(filter).getByRole('button', { name: /^Heat dissipation/ }))
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('link').map((a) => a.getAttribute('data-run'))).toEqual(['R0001'])
    fireEvent.click(within(filter).getByRole('button', { name: /^All runs/ }))
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('link')).toHaveLength(3)

    fireEvent.click(within(screen.getByRole('list', { name: 'Runs' })).getByRole('link', { name: /Run R0001/ }))
    expect(where()).toBe('/maintenance?run=R0001')
    const header = await screen.findByRole('region', { name: 'Run' })
    expect(banner()).toBeInTheDocument()
    expect(header).toHaveTextContent('CNC Lathe 1')
    expect(header).toHaveTextContent('MC01')
    expect(header).toHaveTextContent('Gear pump GP-120')
    expect(within(header).getByRole('link', { name: 'FG01484' })).toHaveAttribute('href', '/maintenance?product=FG01484')
    expect(header).toHaveTextContent('30-Oct-2026, 8:00 AM – 4:00 PM')
    expect(header).toHaveTextContent('Held-out test run')
    expect(header).not.toHaveTextContent(DEMO_WORDS)
    expect(header).toHaveTextContent('2 flagged (Tool wear 1 · Heat dissipation 1)')
    // the legend of the shading: normal and the 4 fault types
    const legend = screen.getByRole('list', { name: 'Shading' })
    expect(within(legend).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['Normal: no shade', 'Tool wear', 'Heat dissipation', 'Power', 'Overstrain'])
    // the path back: Machines › CNC Lathe 1 › Run R0001
    const path = screen.getByRole('navigation', { name: 'Machine Health path' })
    expect(within(path).getByRole('link', { name: 'CNC Lathe 1' })).toHaveAttribute('href', '/maintenance?machine=MC01')
    // the first reading: a normal one
    expect(selectedReading().getByRole('heading', { name: 'Reading 1 of 6' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Selected reading' }).querySelector('[data-model-result]')).toHaveTextContent('Consistent with normal operation')
    // the five charts, drawn
    // the lazy chart file (ECharts) loads slowly while every test file runs at once
    await waitFor(() => expect(document.querySelectorAll('[data-reading-chart]')).toHaveLength(5), { timeout: 10000 })
    expect(screen.getByRole('list', { name: 'Events' })).toHaveTextContent('Tool replacement')
    expect(callsTo(fetch, '/api/maintenance/run?id=R0001', 'GET')).toHaveLength(1)
    expect(callsTo(fetch, '/api/maintenance', 'GET')).toHaveLength(1) // the overview is read once
  })

  it('a product is a way in too: filter by the SAP code, open its runs', async () => {
    const fetch = openApp('/maintenance')
    const filter = await screen.findByRole('searchbox', { name: 'Filter the products by SAP code or name' })
    fireEvent.change(filter, { target: { value: 'fg0148' } })
    const products = screen.getByRole('list', { name: 'Products' })
    expect(within(products).getAllByRole('link')).toHaveLength(1)
    fireEvent.change(filter, { target: { value: 'nothing like it' } })
    expect(screen.getByText('No product matches "nothing like it".')).toBeInTheDocument()
    fireEvent.change(filter, { target: { value: 'gear pump' } })
    fireEvent.click(within(screen.getByRole('list', { name: 'Products' })).getByRole('link', { name: /Gear pump GP-120/ }))
    expect(where()).toBe('/maintenance?product=FG01484')
    const runs = await screen.findByRole('list', { name: 'Runs' })
    expect(within(runs).getAllByRole('link')).toHaveLength(1)
    expect(screen.getByRole('region', { name: 'Runs' })).toHaveTextContent('Gear pump GP-120 · FG01484')
    expect(callsTo(fetch, '/api/maintenance/runs?product=FG01484', 'GET')).toHaveLength(1)
  })
})

describe('Machine Health: the reading selector', () => {
  it('moves through the readings and shows the model result against the actual condition', async () => {
    renderRun()
    const result = () => screen.getByRole('region', { name: 'Selected reading' }).querySelector('[data-model-result]')
    const actual = () => screen.getByRole('region', { name: 'Selected reading' }).querySelector('[data-actual]')
    await screen.findByRole('heading', { name: 'Reading 1 of 6' })
    expect(result()).toHaveTextContent('Consistent with normal operation')
    expect(result()).toHaveTextContent('Fault probability 2%')
    expect(actual()).toHaveTextContent('Normal operation')
    expect(actual()).toHaveTextContent('Correct - both normal')
    expect(screen.getByRole('button', { name: 'Previous reading' })).toBeDisabled()
    expect(selectedReading().getByText('Tool wear').nextElementSibling).toHaveTextContent('10 min')
    // power = 40 Nm x 1,500 rpm x 2 pi / 60 = 6.3 kW; wear x torque = 10 x 40 = 400 minNm
    expect(selectedReading().getByText('Power').nextElementSibling).toHaveTextContent('6.3 kW')
    expect(selectedReading().getByText('Wear x torque').nextElementSibling).toHaveTextContent('400 minNm')

    fireEvent.click(screen.getByRole('button', { name: 'Next reading' }))
    expect(screen.getByRole('heading', { name: 'Reading 2 of 6' })).toBeInTheDocument()

    // the next flagged reading: tool wear, caught
    fireEvent.click(screen.getByRole('button', { name: 'Next flagged' }))
    expect(screen.getByRole('heading', { name: 'Reading 4 of 6' })).toBeInTheDocument()
    expect(result()).toHaveTextContent('Possible tool wear issue')
    expect(result()).toHaveTextContent('Fault probability 91%')
    expect(actual()).toHaveTextContent('Tool wear failure')
    expect(actual()).toHaveTextContent('Caught - the model found this fault')
    expect(selectedReading().getByText('Tool wear').nextElementSibling).toHaveTextContent('210 min')

    // the slider (arrow keys move it): a missed one, then a false alarm
    const slider = screen.getByRole('slider', { name: 'Reading' })
    expect(slider).toHaveAttribute('aria-valuetext', 'Reading 4 of 6, 30-Oct-2026, 9:30 AM')
    fireEvent.change(slider, { target: { value: '4' } })
    expect(result()).toHaveTextContent('Consistent with normal operation')
    expect(actual()).toHaveTextContent('Missed - the model did not flag this fault')
    fireEvent.change(slider, { target: { value: '5' } })
    expect(result()).toHaveTextContent('Possible heat dissipation issue')
    expect(actual()).toHaveTextContent('False alarm - flagged, but the machine was normal')
    expect(screen.getByRole('button', { name: 'Next reading' })).toBeDisabled()

    // an event's button goes to the reading nearest it; a click on a chart point picks that reading
    fireEvent.click(screen.getByRole('button', { name: /Go to the reading at/ }))
    expect(screen.getByRole('heading', { name: 'Reading 6 of 6' })).toBeInTheDocument()
    await waitFor(() => expect(charts.filter((c) => !c.disposed)).toHaveLength(5), { timeout: 10000 })
    const chart = charts.find((c) => !c.disposed)!
    const click = chart.on.mock.calls.find(([name]) => name === 'click')![1] as (params: unknown) => void
    act(() => click({ dataIndex: 2 }))
    expect(screen.getByRole('heading', { name: 'Reading 3 of 6' })).toBeInTheDocument()
    // every chart draws the selected reading's line there
    await waitFor(() => {
      for (const c of charts.filter((x) => !x.disposed)) {
        const lines = (c.option?.series[0].markLine.data ?? []) as Option[]
        expect(lines.find((l) => l.name === 'Selected reading')?.xAxis).toBe(2)
      }
    })
  })
})

function renderRun(replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  renderAt('/maintenance?run=R0001', <MaintenancePage run="R0001" />)
  return fetch
}

describe('Machine Health: before the ML step, and failures', () => {
  it('ready false: says to run the ML step first (the note still on top)', async () => {
    fakeFetch({ '/api/maintenance': { body: { ...OVERVIEW, ready: false, machines: [], products: [], model: null } } })
    renderAt('/maintenance', <MaintenancePage />)
    expect(await screen.findByText(/Run the ML step first/)).toBeInTheDocument()
    expect(banner()).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'The model' })).not.toBeInTheDocument()
  })

  it('a failed overview shows the red box, and Try again asks again', async () => {
    const fetch = fakeFetch({ '/api/maintenance': { status: 503, body: { detail: 'The maintenance data is not available right now.' } } })
    renderAt('/maintenance', <MaintenancePage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The maintenance data is not available right now.')
    expect(banner()).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(callsTo(fetch, '/api/maintenance', 'GET')).toHaveLength(2))
  })

  it('an unknown run shows the server message', async () => {
    renderRun({ ...REPLIES, '/api/maintenance/run?id=R0001': { status: 404, body: { detail: 'No run R0001.' } } })
    expect(await screen.findByRole('alert')).toHaveTextContent('No run R0001.')
    expect(screen.queryByRole('region', { name: 'Selected reading' })).not.toBeInTheDocument()
  })
})

// ------------------------------------------------------------------------------------------------ 15-Dec: the Isolation Forest

const ANOMALY_OVERVIEW = withAnomaly(OVERVIEW)
const ANOMALY_REPLIES: Replies = {
  ...REPLIES,
  '/api/maintenance': { body: ANOMALY_OVERVIEW },
  '/api/maintenance/alarms?status=open': { body: ALARMS_OPEN },
  '/api/maintenance/alarms?status=reviewed': { body: ALARMS_REVIEWED },
  '/api/maintenance/alarms?status=all': { body: ALARMS_ALL },
  '/api/maintenance/alarms?status=open&machine=MC02': { body: { alarms: [], causes: [], error: null } },
  '/api/maintenance/run?id=R0090': { body: ANOMALY_DETAIL },
}

describe('Machine Health: the Isolation Forest helpers', () => {
  it('writes the input furthest from normal, the shares, the statuses and the reviews in plain words', () => {
    expect(deviationText('Torque', 40.2)).toBe('Torque 40.2 % above normal')
    expect(deviationText('Rotational speed', -8)).toBe('Rotational speed 8.0 % below normal')
    expect(deviationText('Torque', null)).toBe('Torque is furthest from normal')
    expect(deviationText(null, 12)).toBe('')
    expect(shareText(31, 35)).toBe('31 of 35 (88.6%)')
    expect(shareText(0, 0)).toBe('0 of 0')
    expect(shareText(undefined, 35)).toBe('-')
    expect(statusText('Known fault', 'Tool Wear Failure')).toBe('Known fault: tool wear')
    expect(statusText('Unknown problem', 'No Failure')).toBe('Unknown problem')
    expect(statusText(null)).toBe('-')
    expect(reviewText({ verdict: 'confirmed', cause: 'Bearing wear' })).toBe('Confirmed: Bearing wear')
    expect(reviewText({ verdict: 'false_alarm', cause: '' })).toBe('False alarm')
    expect(alarmSpans(ANOMALY_DETAIL.readings)).toEqual([{ from: 3, to: 5 }])
    expect(hasAnomaly(ANOMALY_DETAIL.readings)).toBe(true)
    expect(hasAnomaly(DETAIL.readings)).toBe(false) // an older reply
  })

  it('a chart rings the unusual readings and boxes the alarm stretches - and stays as before without them', () => {
    const option = readingOption({
      chart: READING_CHARTS[0], readings: ANOMALY_DETAIL.readings, events: [], selected: 0, colours: readColours('light'), narrow: false,
    }) as Option
    expect(option.series.map((s: Option) => s.name)).toEqual(['Fault probability', 'Unusual readings'])
    const marks = option.series[1]
    expect(marks.type).toBe('scatter')
    expect(marks.data).toEqual([null, 3, null, 3, 3, 3, null, null])
    expect(marks.markArea.data.map((a: Option[]) => [a[0].xAxis, a[1].xAxis, a[0].name])).toEqual([[3, 6, 'Alarm']])
    expect(option.tooltip.formatter([{ dataIndex: 4 }])).toContain('Status: Unknown problem (alarm) - Temperature gap 40.2 % above normal')
    const old = readingOption({
      chart: READING_CHARTS[0], readings: DETAIL.readings, events: [], selected: 0, colours: readColours('light'), narrow: false,
    }) as Option
    expect(old.series).toHaveLength(1)
    expect(old.tooltip.formatter([{ dataIndex: 3 }])).not.toContain('Status:')
  })
})

describe('Machine Health: the start page with the Isolation Forest', () => {
  it('shows the two models side by side with the key message, and the machines by status', async () => {
    openApp('/maintenance', ANOMALY_REPLIES)
    const two = await screen.findByRole('region', { name: 'Two models, side by side' })
    expect(two).not.toHaveTextContent(DEMO_WORDS)
    // the Random Forest card (the model card, as before) and the Isolation Forest card
    const rf = within(two).getByRole('region', { name: 'The model' })
    expect(rf).toHaveTextContent('Random Forest: names the 4 known faults')
    expect(rf.querySelector('[data-model-accuracy]')).toHaveTextContent('93.5%')
    const iso = within(two).getByRole('region', { name: 'Isolation Forest' })
    expect(iso).toHaveTextContent('from 2,412 readings the maintenance log calls normal')
    expect(iso).toHaveTextContent('It needs no fault labels')
    expect(iso.querySelector('[data-if-level]')).toHaveTextContent('Alarm level Balanced (flags what is above 99% of the normal training readings)')
    expect(iso.querySelector('[data-if-level]')).toHaveTextContent('an alarm needs 3 unusual readings in a row')
    expect(iso.querySelector('[data-if-tile="unknown"]')).toHaveTextContent('88.6%')
    expect(iso.querySelector('[data-if-tile="unknown"]')).toHaveTextContent('31 of 35 (88.6%)')
    expect(iso.querySelector('[data-if-tile="known"]')).toHaveTextContent('80 of 120 (66.7%)')
    expect(iso.querySelector('[data-if-tile="false-alarms"]')).toHaveTextContent('1.1%of the normal readings flagged as unusual (10 of 900 (1.1%))')
    expect(iso.querySelector('[data-if-tile="normal-runs"]')).toHaveTextContent('1 of 8')
    const message = within(two).getByRole('note', { name: 'Key message' })
    expect(message).toHaveTextContent('the Random Forest called 33 of 35 unknown-fault readings normal')
    expect(message).toHaveTextContent('the Isolation Forest caught 31')
    // the machines: the readings by status and the alarms
    const machines = screen.getByRole('list', { name: 'Machines' })
    const lathe = within(machines).getByRole('link', { name: /CNC Lathe 1/ })
    expect(lathe.querySelector('[data-machine-statuses]')).toHaveTextContent('Readings: Normal 1,180 · Known fault 64 · Unknown problem 22')
    expect(lathe.querySelector('[data-machine-alarms]')).toHaveTextContent('3 alarms')
    expect(within(machines).getByRole('link', { name: /Milling Centre 2/ }).querySelector('[data-machine-alarms]')).toHaveTextContent('No alarms')
    expect(screen.getByRole('list', { name: 'Products' })).toBeInTheDocument()
  })

  it('lists the 4 limits: the input off, the alarm levels, the review loop and the plant data', async () => {
    openApp('/maintenance', ANOMALY_REPLIES)
    const limits = await screen.findByRole('region', { name: 'Limits and how we handle them' })
    expect(limits.querySelectorAll('[data-limit]')).toHaveLength(4)
    expect(within(limits).getByRole('region', { name: /^Limit 1/ })).toHaveTextContent("e.g. 'Torque 40.2 % above normal'")
    const two = within(limits).getByRole('region', { name: /^Limit 2/ })
    expect(two).toHaveTextContent('an alarm needs 3 unusual readings in a row in one run')
    // the alarm levels, by percentile, the chosen one marked
    const table = within(two).getByRole('table', { name: 'Alarm levels' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => r.getAttribute('data-level'))).toEqual(['Very sensitive', 'Sensitive', 'Balanced', 'Strict', 'Very strict'])
    const chosen = rows[2]
    expect(chosen).toHaveAttribute('aria-current', 'true')
    expect(chosen).toHaveTextContent('Balanced(99%)Chosen')
    expect(chosen).toHaveTextContent('1.1%')
    expect(chosen).toHaveTextContent('66.7%')
    expect(within(chosen).getAllByRole('cell').map((c) => c.textContent).slice(3)).toEqual(['5 of 6', '5 of 5', '1 of 8'])
    expect(table.querySelectorAll('[data-chosen]')).toHaveLength(1)
    // the review loop
    const three = within(limits).getByRole('region', { name: /^Limit 3/ })
    expect(three.querySelector('[data-review-stat="total"]')).toHaveTextContent('7')
    expect(three.querySelector('[data-review-stat="confirmed"]')).toHaveTextContent('5')
    expect(three.querySelector('[data-review-stat="false-alarms"]')).toHaveTextContent('2')
    expect(three.querySelector('[data-review-stat="open"]')).toHaveTextContent('4')
    expect(three.querySelector('[data-review-stat="waiting"]')).toHaveTextContent('Waiting for the next training1')
    expect(three.querySelector('[data-cause="Bearing wear"]')).toHaveTextContent('Bearing wear31 readingsLearned')
    expect(three.querySelector('[data-cause="Coolant blockage"]')).toHaveTextContent('Needs 8 readings')
    const second = three.querySelector('[data-reviews-model]') as HTMLElement
    expect(second).toHaveTextContent('Random Forest + reviews')
    expect(second).toHaveTextContent('names 80% of the unknown-fault readings')
    expect(second).toHaveTextContent('Learned causes: Bearing wear')
    // the plant data
    const four = within(limits).getByRole('region', { name: /^Limit 4/ })
    expect(four).toHaveTextContent('It learns only from the data it is given')
    expect(four).toHaveTextContent('What the model needs from the plant')
    expect(four).toHaveTextContent('Temperature, spindle speed, torque, vibration and motor current')
    expect(four).toHaveTextContent('Many CNC controllers already record these')
    expect(four).toHaveTextContent('Which machine, when, and why')
    expect(four).toHaveTextContent('A few months of both')
    expect(within(four).getByRole('list', { name: 'How it would run' }).querySelectorAll('li')).toHaveLength(4)
  })

  it('no reviews model yet: says when it comes', async () => {
    const overview = { ...ANOMALY_OVERVIEW, reviews: { ...ANOMALY_OVERVIEW.reviews!, reviews_model: null } }
    openApp('/maintenance', { ...ANOMALY_REPLIES, '/api/maintenance': { body: overview } })
    const three = await screen.findByRole('region', { name: /^Limit 3/ })
    expect(three).toHaveTextContent('No "Random Forest + reviews" model yet')
    expect(three).toHaveTextContent('at least 8 reviewed readings')
  })

  it('an older reply (no anomaly keys, or null ones): the page as before', async () => {
    for (const body of [OVERVIEW, { ...OVERVIEW, anomaly: null, alarm_levels: [], reviews: null }]) {
      const fetch = fakeFetch({ ...REPLIES, '/api/maintenance': { body } })
      const view = renderAt('/maintenance', <MaintenancePage />)
      const model = await screen.findByRole('region', { name: 'The model' })
      expect(model).toHaveTextContent('The model')
      expect(screen.queryByRole('region', { name: 'Two models, side by side' })).not.toBeInTheDocument()
      expect(screen.queryByRole('region', { name: 'Limits and how we handle them' })).not.toBeInTheDocument()
      expect(screen.queryByRole('group', { name: 'Machine Health view' })).not.toBeInTheDocument()
      expect(document.querySelector('[data-machine-anomaly]')).toBeNull()
      expect(fetch.mock.calls.some(([url]) => String(url).includes('/alarms'))).toBe(false)
      view.unmount()
    }
  })
})

describe('Machine Health: the alarms and the review', () => {
  async function openAlarms(replies: Replies = ANOMALY_REPLIES) {
    const fetch = openApp('/maintenance', replies)
    const tabs = await screen.findByRole('group', { name: 'Machine Health view' })
    const alarmsTab = within(tabs).getByRole('button', { name: /Alarms/ })
    expect(alarmsTab).toHaveTextContent('Alarms (4 open)')
    fireEvent.click(alarmsTab)
    return fetch
  }

  it('lists the open alarms with what is off, and filters by reviewed / all and by machine', async () => {
    const fetch = await openAlarms()
    const list = await screen.findByRole('list', { name: 'Alarm list' })
    const open = list.querySelector('[data-alarm="A-R0090-4321"]') as HTMLElement
    expect(open).toHaveTextContent('Alarm A-R0090-4321')
    expect(open).toHaveTextContent('Unknown problem')
    expect(open).toHaveTextContent('Open - not reviewed')
    expect(open).toHaveTextContent('Held-out test run')
    expect(open).toHaveTextContent('CNC Lathe 1 (MC01) · SAP code FG01484 · 02-Nov-2026, 9:00 AM – 11:30 AM · 6 readings')
    expect(open.querySelector('[data-alarm-why]')).toHaveTextContent('Temperature gap 40.2 % above normal')
    expect(within(open).getByRole('link', { name: 'R0090' })).toHaveAttribute('href', '/maintenance?run=R0090')
    expect(within(open).getByRole('button', { name: /Confirm fault/ })).toBeInTheDocument()
    expect(within(open).getByRole('button', { name: /False alarm/ })).toBeInTheDocument()
    expect(callsTo(fetch, '/api/maintenance/alarms?status=open', 'GET')).toHaveLength(1)

    // reviewed: a seeded review carries no mark (18-Dec: no demo words), the false alarm shows who and the note
    fireEvent.click(screen.getByRole('button', { name: 'Reviewed' }))
    await waitFor(() => expect(document.querySelector('[data-alarm="A-R0089-4200"]')).not.toBeNull())
    const demo = document.querySelector('[data-alarm="A-R0089-4200"]') as HTMLElement
    expect(demo.querySelector('[data-alarm-review]')).toHaveTextContent('Confirmed: Bearing wear')
    expect(demo).not.toHaveTextContent(DEMO_WORDS)
    expect(demo).toHaveTextContent('Change the review')
    const wrong = document.querySelector('[data-alarm="A-R0092-4500"]') as HTMLElement
    expect(wrong.querySelector('[data-alarm-review]')).toHaveTextContent('False alarm')
    expect(wrong.querySelector('[data-alarm-reviewed]')).toHaveTextContent('Reviewed by asha · 15-Dec-2026, 10:00 AM · "Coolant changed"')
    expect(wrong.querySelector('[data-alarm-why]')).toHaveTextContent('Rotational speed 8.0 % below normal')
    expect(document.querySelector('[data-alarm="A-R0090-4321"]')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'All' }))
    await waitFor(() => expect(screen.getByRole('list', { name: 'Alarm list' }).querySelectorAll('[data-alarm]')).toHaveLength(3))

    // open, one machine
    fireEvent.click(screen.getByRole('button', { name: 'Open' }))
    fireEvent.change(screen.getByRole('combobox', { name: 'Machine' }), { target: { value: 'MC02' } })
    expect(await screen.findByText('No open alarms - every alarm here has a review.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/maintenance/alarms?status=open&machine=MC02', 'GET')).toHaveLength(1)
  })

  it('confirm fault: the cause from the known causes, POST, the list read again', async () => {
    let reviewed = false
    const fetch = await openAlarms({
      ...ANOMALY_REPLIES,
      '/api/maintenance/alarms?status=open': () => ({ body: reviewed ? { ...ALARMS_OPEN, alarms: [] } : ALARMS_OPEN }),
      '/api/maintenance/review': (init) => {
        reviewed = true
        const body = JSON.parse(String(init?.body))
        return { body: { review: { ...body, reviewed_by: 'asha', reviewed_at: '2026-12-15T11:00:00', demo: false }, error: null } }
      },
    })
    const list = await screen.findByRole('list', { name: 'Alarm list' })
    fireEvent.click(within(list).getByRole('button', { name: /Confirm fault/ }))
    const form = screen.getByRole('form', { name: 'Confirm fault A-R0090-4321' })
    // no cause: a note, nothing sent
    fireEvent.click(within(form).getByRole('button', { name: 'Save review' }))
    expect(within(form).getByRole('alert')).toHaveTextContent('Write the cause')
    expect(callsTo(fetch, '/api/maintenance/review')).toHaveLength(0)
    // the known causes are offered (the buttons and the input's suggestions)
    const known = within(form).getByRole('group', { name: 'Known causes' })
    expect(within(known).getAllByRole('button').map((b) => b.textContent)).toEqual(['Bearing wear', 'Coolant blockage'])
    expect([...form.querySelectorAll('datalist option')].map((o) => o.getAttribute('value'))).toEqual(['Bearing wear', 'Coolant blockage'])
    fireEvent.click(within(known).getByRole('button', { name: 'Bearing wear' }))
    expect(within(form).getByRole('combobox', { name: 'Cause' })).toHaveValue('Bearing wear')
    fireEvent.change(within(form).getByRole('textbox', { name: 'Note (optional)' }), { target: { value: 'Spindle noisy' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Save review' }))
    await waitFor(() => expect(callsTo(fetch, '/api/maintenance/review')).toEqual([
      { alarm_id: 'A-R0090-4321', verdict: 'confirmed', cause: 'Bearing wear', note: 'Spindle noisy' },
    ]))
    const post = fetch.mock.calls.find(([url]) => url === '/api/maintenance/review')!
    expect((post[1]?.headers as Record<string, string>)['Content-Type']).toBe('application/json')
    expect(post[1]?.headers).toHaveProperty('X-CSRFToken')
    expect(await screen.findByRole('status')).toHaveTextContent('Saved: alarm A-R0090-4321 confirmed as "Bearing wear".')
    expect(await screen.findByText('No open alarms - every alarm here has a review.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/maintenance/alarms?status=open', 'GET')).toHaveLength(2)
    await waitFor(() => expect(callsTo(fetch, '/api/maintenance', 'GET')).toHaveLength(2)) // the counts read again
  })

  it('false alarm: POST with the note; a refused review shows the server message', async () => {
    let answer: 'refuse' | 'ok' = 'refuse'
    const fetch = await openAlarms({
      ...ANOMALY_REPLIES,
      '/api/maintenance/review': () => (answer === 'refuse'
        ? { status: 404, body: { detail: 'No alarm A-R0090-4321.' } }
        : { body: { review: { verdict: 'false_alarm', cause: '', note: '', reviewed_by: 'asha', reviewed_at: '2026-12-15T11:00:00', demo: false }, error: null } }),
    })
    const list = await screen.findByRole('list', { name: 'Alarm list' })
    fireEvent.click(within(list).getByRole('button', { name: /False alarm/ }))
    const form = screen.getByRole('form', { name: 'False alarm A-R0090-4321' })
    expect(within(form).queryByRole('combobox', { name: 'Cause' })).not.toBeInTheDocument()
    fireEvent.change(within(form).getByRole('textbox', { name: 'Note (optional)' }), { target: { value: '  Coolant changed ' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Save review' }))
    expect(await within(form).findByRole('alert')).toHaveTextContent('No alarm A-R0090-4321.')
    expect(callsTo(fetch, '/api/maintenance/review')).toEqual([
      { alarm_id: 'A-R0090-4321', verdict: 'false_alarm', cause: '', note: 'Coolant changed' },
    ])
    answer = 'ok'
    fireEvent.click(within(form).getByRole('button', { name: 'Save review' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Saved: alarm A-R0090-4321 marked as a false alarm.')
    // Cancel closes a form without sending
    fireEvent.click(within(screen.getByRole('list', { name: 'Alarm list' })).getByRole('button', { name: /Confirm fault/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
    expect(callsTo(fetch, '/api/maintenance/review')).toHaveLength(2)
  })

  it('a failed alarms list shows the red box', async () => {
    await openAlarms({ ...ANOMALY_REPLIES, '/api/maintenance/alarms?status=open': { status: 503, body: { detail: 'MySQL is not reachable.' } } })
    expect(await screen.findByRole('alert')).toHaveTextContent('MySQL is not reachable.')
  })
})

describe('Machine Health: a run with the Isolation Forest', () => {
  it("marks the unusual readings and the alarm, shows the status and the input off, and reviews the run's alarm", async () => {
    let reviewed = false
    const fetch = fakeFetch({
      ...ANOMALY_REPLIES,
      '/api/maintenance/run?id=R0090': () => ({
        body: reviewed
          ? { ...ANOMALY_DETAIL, alarms: [{ ...OPEN_ALARM, review: { verdict: 'confirmed', cause: 'Bearing wear', note: '', reviewed_by: 'asha', reviewed_at: '2026-12-15T11:00:00', demo: false } }] }
          : ANOMALY_DETAIL,
      }),
      '/api/maintenance/review': (init) => {
        reviewed = true
        return { body: { review: { ...JSON.parse(String(init?.body)), reviewed_by: 'asha', reviewed_at: '2026-12-15T11:00:00', demo: false }, error: null } }
      },
    })
    renderAt('/maintenance?run=R0090', <MaintenancePage run="R0090" />)
    const header = await screen.findByRole('region', { name: 'Run' })
    expect(header.querySelector('[data-run-anomaly]')).toHaveTextContent('Isolation Forest: 4 unusual · 1 alarm · 4 unknown problem')
    // the first reading: normal; the next unusual one (alone: no alarm), then one in the alarm
    const panel = () => screen.getByRole('region', { name: 'Selected reading' })
    expect(panel().querySelector('[data-reading-status]')).toHaveTextContent('Normal')
    fireEvent.click(screen.getByRole('button', { name: 'Next unusual' }))
    expect(screen.getByRole('heading', { name: 'Reading 2 of 8' })).toBeInTheDocument()
    expect(panel().querySelector('[data-reading-status]')).toHaveTextContent('Unknown problem')
    expect(panel().querySelector('[data-reading-unusual]')).toBeInTheDocument()
    expect(panel().querySelector('[data-reading-alarm]')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Next unusual' }))
    expect(screen.getByRole('heading', { name: 'Reading 4 of 8' })).toBeInTheDocument()
    expect(panel().querySelector('[data-reading-alarm]')).toHaveTextContent('Part of an alarm')
    expect(panel().querySelector('[data-reading-top-input]')).toHaveTextContent('Furthest from normal: Temperature gap 30.4 % above normal (13.2 against a normal 10.1)')
    expect(panel().querySelector('[data-reading-anomaly]')).toHaveTextContent('Anomaly score 0.6')
    // the legend and the charts
    const legend = screen.getByRole('list', { name: 'Shading' })
    expect(legend.querySelector('[data-legend="unusual"]')).toHaveTextContent('Unusual reading')
    expect(legend.querySelector('[data-legend="alarm"]')).toHaveTextContent('Alarm')
    expect(screen.getByRole('region', { name: 'Readings over the run' })).toHaveTextContent('an alarm (1 in this run)')
    await waitFor(() => expect(charts.filter((c) => !c.disposed)).toHaveLength(5), { timeout: 10000 })
    for (const c of charts.filter((x) => !x.disposed)) {
      const marks = (c.option?.series ?? []).find((s: Option) => s.name === 'Unusual readings')
      expect(marks.markArea.data.map((a: Option[]) => [a[0].xAxis, a[1].xAxis])).toEqual([[3, 6]])
    }
    // the run's alarm: confirm it; the run is read again and the selected reading stays
    const alarms = screen.getByRole('region', { name: 'Alarms in this run' })
    const item = alarms.querySelector('[data-alarm="A-R0090-4321"]') as HTMLElement
    expect(item.querySelector('[data-alarm-why]')).toHaveTextContent('Temperature gap 40.2 % above normal')
    expect(within(item).queryByRole('link', { name: 'R0090' })).not.toBeInTheDocument()
    fireEvent.click(within(item).getByRole('button', { name: /Confirm fault/ }))
    const form = within(alarms).getByRole('form', { name: 'Confirm fault A-R0090-4321' })
    // the causes come from the overview's reviews
    expect(within(within(form).getByRole('group', { name: 'Known causes' })).getAllByRole('button').map((b) => b.textContent))
      .toEqual(['Bearing wear', 'Coolant blockage'])
    fireEvent.change(within(form).getByRole('combobox', { name: 'Cause' }), { target: { value: 'Bearing wear' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Save review' }))
    expect(await within(alarms).findByRole('status')).toHaveTextContent('Saved: alarm A-R0090-4321 confirmed as "Bearing wear".')
    await waitFor(() => expect(alarms.querySelector('[data-alarm-review]')).toHaveTextContent('Confirmed: Bearing wear'))
    expect(callsTo(fetch, '/api/maintenance/run?id=R0090', 'GET')).toHaveLength(2)
    expect(screen.getByRole('heading', { name: 'Reading 4 of 8' })).toBeInTheDocument()
  })

  it('no demo / simulated / synthetic word anywhere: start page, alarms (all), a machine\'s runs and a run', async () => {
    const fetch = fakeFetch({
      ...ANOMALY_REPLIES,
      '/api/maintenance/run?id=R0090': { body: { ...ANOMALY_DETAIL,
        events: [{ event_id: 9, event_time: '2026-11-02T11:00:00', event_type: 'Bearing service', outcome: 'Operator alarm (simulated)' }],
        alarms: [{ ...OPEN_ALARM, review: { verdict: 'confirmed', cause: 'Bearing wear', note: 'Demo review (SIMULATED data).', reviewed_by: null, reviewed_at: '2026-12-15T11:00:00', demo: true } }] } },
    })
    window.history.pushState(null, '', '/maintenance')
    const { unmount } = render(<App />)
    await screen.findByRole('region', { name: 'Two models, side by side' })
    expect(pageWords()).not.toMatch(DEMO_WORDS)
    fireEvent.click(within(screen.getByRole('group', { name: 'Machine Health view' })).getByRole('button', { name: /Alarms/ }))
    await screen.findByRole('list', { name: 'Alarm list' })
    fireEvent.click(screen.getByRole('button', { name: 'All' }))
    await waitFor(() => expect(document.querySelector('[data-alarm="A-R0089-4200"]')).not.toBeNull())
    expect(pageWords()).not.toMatch(DEMO_WORDS)
    unmount()
    renderAt('/maintenance?run=R0090', <MaintenancePage run="R0090" />)
    await screen.findByRole('region', { name: 'Run' })
    expect(screen.getByRole('list', { name: 'Events' })).toHaveTextContent('Bearing service')
    expect(pageWords()).not.toMatch(DEMO_WORDS)
    expect(callsTo(fetch, '/api/maintenance/run?id=R0090', 'GET')).toHaveLength(1)
  })

  it('the run list shows the unusual readings and alarms of a run', async () => {
    openApp('/maintenance?machine=MC01', { ...ANOMALY_REPLIES, '/api/maintenance/runs?machine=MC01': { body: { runs: [ANOMALY_RUN, RUN2], error: null } } })
    const runs = await screen.findByRole('list', { name: 'Runs' })
    const card = within(runs).getByRole('link', { name: /Run R0090/ })
    expect(card.querySelector('[data-run-unusual]')).toHaveTextContent('4 unusual')
    expect(card.querySelector('[data-run-alarms]')).toHaveTextContent('1 alarm')
    expect(within(runs).getByRole('link', { name: /Run R0002/ }).querySelector('[data-run-alarms]')).toBeNull()
  })

  it('an older run reply: no anomaly block, marks or alarms panel', async () => {
    renderRun()
    await screen.findByRole('heading', { name: 'Reading 1 of 6' })
    expect(document.querySelector('[data-reading-anomaly]')).toBeNull()
    expect(document.querySelector('[data-run-anomaly]')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Next unusual' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Alarms in this run' })).not.toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Shading' }).querySelector('[data-legend="unusual"]')).toBeNull()
  })
})
