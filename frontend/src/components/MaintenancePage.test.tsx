// Machine Health (/maintenance, every user) - 09-Dec: Predictive Maintenance on simulated machine data. The
// SIMULATED DATA note on every view, the model card (accuracy, false alarms, caught / missed per fault type), the
// machine -> runs -> run flow and the product way in (the SAP item code), the run's charts (flagged spans, event and
// selected-reading lines), the reading selector's result in plain words against the simulated condition, the note
// before the ML step has run, and the red boxes when a call fails. 10-Dec: all 5 conditions (normal, tool wear, heat
// dissipation, power, overstrain) - the model card, the run filter with its counts, the per-type badges, the chart
// shading colours and their legend. ECharts and fetch are fakes.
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
  CONDITIONS, FAULT_TYPES, conditionText, faultName, flaggedSpans, flaggedTypesText, maintenancePath, nearestReading,
  periodText, powerKw, probabilityText, resultText, runShows, strainOf, verdictOf,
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

const banner = () => screen.getByRole('note', { name: 'Simulated data' })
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
  it('shows the SIMULATED DATA note and the model card in plain words', async () => {
    openApp('/maintenance')
    const model = await screen.findByRole('region', { name: 'The model' })
    expect(banner()).toHaveTextContent('SIMULATED DATA')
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
    expect(header).toHaveTextContent('Simulated run')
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
  it('moves through the readings and shows the model result against the simulated condition', async () => {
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
