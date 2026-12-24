// Machine Maintenance (/maintenance, every user) - 09-Dec: Predictive Maintenance. No demo / simulated / synthetic word
// anywhere on the page (18-Dec owner rule), the product way in (the SAP item code) -> its runs -> a run, the run's
// charts (flagged spans, event and selected-reading lines), the reading selector's result in plain words against the
// actual condition, the note before the ML step has run, and the red boxes when a call fails. 10-Dec: all 5 conditions
// (normal, tool wear, heat dissipation, power, overstrain) - the run filter with its counts, the per-type badges, the
// chart shading colours and their legend. ECharts and fetch are fakes.
// 22-Dec (owner): the start page is the Machines flow (MaintenanceMachines.test.tsx); the "Two models" section, the
// limits and the Alarms tab are gone, and a run shows no unusual-reading / alarm marks or review buttons even when the
// reply still carries them (test/maintenanceReplies.ts). No "> Details" links: one "Show details" toggle at the top of
// the run page shows a short description box to the right of every chart (hidden by default). The "Or start from a
// product" section (product cards + search) is gone from the start page; a product's runs (?product=) stay, opened
// from the Product Lifecycle page's "Machine Maintenance" link.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { readColours } from '../charts/chartOption'
import { READING_CHARTS, faultColour, readingOption } from '../charts/maintenanceOption'
import type { MaintenanceOverview, MaintenanceReading, MaintenanceRun, MaintenanceRunDetail } from '../maintenanceTypes'
import { parseRoute } from '../router'
import { charts } from '../test/fakeEcharts'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import { MACHINES } from '../test/maintenanceMachinesReplies'
import { ANOMALY_DETAIL, OPEN_ALARM, withAnomaly } from '../test/maintenanceReplies'
import {
  CONDITIONS, FAULT_TYPES, alarmSpans, conditionText, deviationText, faultName, flaggedSpans, flaggedTypesText, hasAnomaly,
  maintenancePath, nearestReading, periodText, powerKw, probabilityText, resultText, reviewText, runShows, shareText,
  statusText, strainOf, verdictOf,
} from './maintenanceData'
import MaintenancePage, { maintenanceHelpContext } from './MaintenancePage'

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
  part: { code: 'MC-SH-01', name: 'Ground drive shaft' },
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
  '/api/maintenance/runs?product=FG01484': { body: { runs: [RUN, RUN2, RUN3], error: null } },
  '/api/maintenance/run?id=R0001': { body: DETAIL },
  '/api/maintenance/machines': { body: MACHINES },
}


const where = () => window.location.pathname + window.location.search

/** The whole app at an address (the page's own links change the address and so the view). */
function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}



// 18-Dec owner rule: no demo / simulated / synthetic word on the page
const DEMO_WORDS = /\b(demo|simulated|simulation|synthetic|sample data|generated|real data)\b/i

/** Every word on the page a person can see or hear: the text, the labels and the tooltips. */
function pageWords(): string {
  const attrs = [...document.querySelectorAll('[aria-label], [title]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}
/** The finished product of the runs: never on this page (23-Dec, owner). */
const PRODUCT_WORDS = /Gear pump|FG\d{5}|SAP code/i
const selectedReading = () => within(screen.getByRole('region', { name: 'Selected reading' }))


describe('Machine Maintenance: the helpers', () => {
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
    const none = { kind: 'maintenance', machine: '', product: '', run: '', type: '', category: '' }
    expect(parseRoute('/maintenance')).toEqual(none)
    expect(parseRoute('/maintenance/', '?machine=MC01')).toEqual({ ...none, machine: 'MC01' })
    expect(parseRoute('/maintenance', '?product=FG01484')).toEqual({ ...none, product: 'FG01484' })
    expect(parseRoute('/maintenance', '?run=R0001')).toEqual({ ...none, run: 'R0001' })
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

describe('Machine Maintenance: the 5 conditions (10-Dec: power and overstrain added)', () => {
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

describe('Machine Maintenance: the start page', () => {
  it('opens on the Machines cards (no product section); in the menu, lit, with its titles', async () => {
    const fetch = openApp('/maintenance')
    expect(await screen.findByRole('list', { name: 'Machine types' })).toBeInTheDocument()
    // 22-Dec: the machines as chips on the closed cards, without a click (name + healthy-run %)
    expect(within(screen.getByRole('list', { name: 'Turning centre machine maintenance' })).getAllByRole('button')
      .map((c) => c.textContent)).toEqual(['L-0156%', 'L-0248%'])
    expect(screen.getByRole('button', { name: 'VMC-03 43%' })).toHaveAttribute('data-machine-chip', 'MC03')
    expect(screen.queryByText(/Or start from a product/)).toBeNull()
    expect(screen.queryByRole('list', { name: 'Products' })).toBeNull()
    expect(screen.queryByRole('searchbox')).toBeNull()
    expect(screen.queryByText(/SAP code or name/)).toBeNull()
    expect(document.querySelector('[data-about]')).toBeNull() // no note on top
    expect(screen.queryByRole('region', { name: 'The model' })).toBeNull()
    expect(screen.queryByRole('group', { name: 'Machine Maintenance view' })).toBeNull() // no tabs
    const link = screen.getByRole('link', { name: 'Machine Maintenance' })
    expect(link).toHaveAttribute('href', '/maintenance')
    expect(link).toHaveAttribute('aria-current', 'page')
    await waitFor(() => expect(document.title).toBe('Machine Maintenance · SS Manufacturing'))
    expect(screen.getByRole('heading', { level: 1, name: 'Machine Maintenance' })).toBeInTheDocument()
    expect(callsTo(fetch, '/api/maintenance/machines', 'GET')).toHaveLength(1)
    expect(pageWords()).not.toMatch(DEMO_WORDS)
  })

  it('a product\'s runs (the Lifecycle link) -> a run: the address follows; the path goes back to the machine and to Machines', async () => {
    const fetch = openApp('/maintenance?product=FG01484')
    const runs = await screen.findByRole('list', { name: 'Runs' })
    // 23-Dec (owner): the parts the runs made; no product name or SAP code
    expect(within(screen.getByRole('region', { name: 'Runs' })).getByRole('heading', { level: 2, name: 'Runs' })).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Machine Maintenance path' })).getByText('Runs')).toHaveAttribute('aria-current', 'page')
    expect(pageWords()).not.toMatch(PRODUCT_WORDS)
    expect(callsTo(fetch, '/api/maintenance/runs?product=FG01484', 'GET')).toHaveLength(1)
    const first = within(runs).getByRole('link', { name: /Run R0001/ })
    expect(first).toHaveTextContent('Held-out test run')
    expect(first).toHaveTextContent('Ground drive shaft')
    expect(first).toHaveTextContent('CNC Lathe 1')
    expect(first).toHaveTextContent('30-Oct-2026, 8:00 AM – 4:00 PM')
    expect(first).toHaveTextContent('6 readings')
    expect(first).toHaveTextContent('2 flagged')
    expect(within(runs).getByRole('link', { name: /Run R0002/ })).not.toHaveTextContent('Held-out test run')
    expect(first.querySelector('[data-flag-type="Tool Wear Failure"]')).toHaveTextContent('Tool wear 1')
    expect(within(runs).getByRole('link', { name: /Run R0003/ }).querySelector('[data-flag-type="Power Failure"]'))
      .toHaveTextContent('Power 4')

    // the filter by the model's result: all 5 conditions with their runs, even a 0
    const group = screen.getByRole('group', { name: "Show runs by the model's result" })
    const buttons = within(group).getAllByRole('button')
    expect(buttons.map((b) => b.textContent)).toEqual([
      'All runs (3)', 'Normal (1)', 'Tool wear (1)', 'Heat dissipation (1)', 'Power (1)', 'Overstrain (1)'])
    expect(buttons[0]).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(within(group).getByRole('button', { name: /^Power/ }))
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('link').map((a) => a.getAttribute('data-run'))).toEqual(['R0003'])
    fireEvent.click(within(group).getByRole('button', { name: /^Normal/ }))
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('link').map((a) => a.getAttribute('data-run'))).toEqual(['R0002'])
    fireEvent.click(within(group).getByRole('button', { name: /^All runs/ }))

    fireEvent.click(within(screen.getByRole('list', { name: 'Runs' })).getByRole('link', { name: /Run R0001/ }))
    expect(where()).toBe('/maintenance?run=R0001')
    const header = await screen.findByRole('region', { name: 'Run' })
    expect(header).toHaveTextContent('CNC Lathe 1')
    // the machine, the part (its name only) and the period - no product, no part code
    expect([...header.querySelectorAll('dt')].map((d) => d.textContent)).toEqual(['Machine', 'Part', 'Run period'])
    expect(within(header).getByText('Part').nextElementSibling).toHaveTextContent(/^Ground drive shaft$/)
    expect(pageWords()).not.toMatch(PRODUCT_WORDS)
    expect(pageWords()).not.toMatch(/MC-SH-01/)
    expect(header).toHaveTextContent('Held-out test run')
    expect(header).toHaveTextContent('2 flagged (Tool wear 1 · Heat dissipation 1)')
    expect(header.querySelector('[data-run-anomaly]')).toBeNull()
    const legend = screen.getByRole('list', { name: 'Shading' })
    expect(within(legend).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['Normal: no shade', 'Tool wear', 'Heat dissipation', 'Power', 'Overstrain'])
    // 23-Dec: the path back: Machines › the machine's type › the machine (its short name) › Run R0001
    const path = screen.getByRole('navigation', { name: 'Machine Maintenance path' })
    expect(within(path).getByRole('link', { name: 'Machines' })).toHaveAttribute('href', '/maintenance')
    expect(await within(path).findByRole('link', { name: 'Turning centre' })).toHaveAttribute('href', '/maintenance?type=turning')
    expect(within(path).getByRole('link', { name: 'L-01' })).toHaveAttribute('href', '/maintenance?machine=MC01')
    expect(within(path).getByText('Run R0001')).toHaveAttribute('aria-current', 'page')
    expect(selectedReading().getByRole('heading', { name: 'Reading 1 of 6' })).toBeInTheDocument()
    await waitFor(() => expect(document.querySelectorAll('[data-reading-chart]')).toHaveLength(5), { timeout: 10000 })
    expect(screen.getByRole('list', { name: 'Events' })).toHaveTextContent('Tool replacement')
    expect(callsTo(fetch, '/api/maintenance/run?id=R0001', 'GET')).toHaveLength(1)
    expect(callsTo(fetch, '/api/maintenance', 'GET')).toHaveLength(1) // the overview is read once

    // Back: the page before was the product's runs - the browser's Back, to them
    fireEvent.click(screen.getByRole('button', { name: 'Back' }))
    await waitFor(() => expect(where()).toBe('/maintenance?product=FG01484'))
    expect(await screen.findByRole('list', { name: 'Runs' })).toBeInTheDocument()

    // "Machines" goes back to the start page with the cards
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Machine Maintenance path' })).getByRole('link', { name: 'Machines' }))
    expect(where()).toBe('/maintenance')
    expect(await screen.findByRole('list', { name: 'Machine types' })).toBeInTheDocument()
  })
})

describe('Machine Maintenance: the reading selector', () => {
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
    expect(actual()?.querySelector('[data-verdict="missed"]')).toHaveClass('text-warning') // 24-Dec: not the red of an error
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

describe('Machine Maintenance: the part of a run (23-Dec)', () => {
  it('an address opened directly shows the part from the run\'s own reply; a run without one has no Part block', async () => {
    renderRun()
    const header = await screen.findByRole('region', { name: 'Run' })
    expect(within(header).getByText('Part').nextElementSibling).toHaveTextContent(/^Ground drive shaft$/)
    cleanup()
    renderRun({ ...REPLIES, '/api/maintenance/run?id=R0001': { body: { ...DETAIL, run: { ...RUN, part: null } } } })
    const bare = await screen.findByRole('region', { name: 'Run' })
    expect([...bare.querySelectorAll('dt')].map((d) => d.textContent)).toEqual(['Machine', 'Run period'])
    expect(pageWords()).not.toMatch(PRODUCT_WORDS)
  })

  it('the page assistant is not told the product', () => {
    expect(JSON.stringify(maintenanceHelpContext(OVERVIEW, { machine: '', run: 'R0001' }))).not.toMatch(/product|Gear pump|FG\d/i)
  })
})

describe('Machine Maintenance: before the ML step, and failures', () => {
  it('ready false: says to run the ML step first (the note still on top)', async () => {
    fakeFetch({ '/api/maintenance': { body: { ...OVERVIEW, ready: false, machines: [], products: [], model: null } } })
    renderAt('/maintenance', <MaintenancePage />)
    expect(await screen.findByText('Run the ML step first.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'The model' })).not.toBeInTheDocument()
  })

  it('a failed overview shows the red box, and Try again asks again', async () => {
    const fetch = fakeFetch({ '/api/maintenance': { status: 503, body: { detail: 'The maintenance data is not available right now.' } } })
    renderAt('/maintenance', <MaintenancePage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The maintenance data is not available right now.')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(callsTo(fetch, '/api/maintenance', 'GET')).toHaveLength(2))
  })

  it('an unknown run shows the server message', async () => {
    renderRun({ ...REPLIES, '/api/maintenance/run?id=R0001': { status: 404, body: { detail: 'No run R0001.' } } })
    expect(await screen.findByRole('alert')).toHaveTextContent('No run R0001.')
    expect(screen.queryByRole('region', { name: 'Selected reading' })).not.toBeInTheDocument()
  })
})

// ------------------------------------------------------------------------------------------------ 15-Dec: the Isolation Forest helpers (still used by the charts' option builder)

describe('Machine Maintenance: the Isolation Forest helpers', () => {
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

const ANOMALY_REPLIES: Replies = {
  ...REPLIES,
  '/api/maintenance': { body: withAnomaly(OVERVIEW) },
  '/api/maintenance/run?id=R0090': { body: ANOMALY_DETAIL },
}

describe('Machine Maintenance: no alarms on the page (22-Dec)', () => {
  it('a run whose reply still carries the alarms: no unusual / alarm marks, no alarm panel, no review buttons', async () => {
    const fetch = fakeFetch(ANOMALY_REPLIES)
    renderAt('/maintenance?run=R0090', <MaintenancePage run="R0090" />)
    const header = await screen.findByRole('region', { name: 'Run' })
    expect(header.querySelector('[data-run-anomaly]')).toBeNull()
    expect(screen.queryByRole('region', { name: 'Alarms in this run' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Confirm fault|False alarm/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Next unusual' })).toBeNull()
    expect(document.querySelector('[data-reading-status]')).toBeNull()
    expect(screen.getByRole('list', { name: 'Shading' }).querySelector('[data-legend="alarm"]')).toBeNull()
    expect(screen.getByRole('list', { name: 'Shading' }).querySelector('[data-legend="unusual"]')).toBeNull()
    await waitFor(() => expect(charts.filter((c) => !c.disposed && c.option)).toHaveLength(5), { timeout: 10000 })
    for (const c of charts.filter((x) => !x.disposed)) {
      expect((c.option?.series ?? []).find((s: Option) => s.name === 'Unusual readings')).toBeUndefined()
    }
    expect(pageWords()).not.toMatch(/\balarms?\b/i)
    expect(callsTo(fetch, '/api/maintenance/alarms?status=open', 'GET')).toHaveLength(0)
    expect(OPEN_ALARM.run_id).toBe('R0090') // the reply's alarm is there - and not shown
  })

  it('no demo / simulated / synthetic word on a run, even when the data says so', async () => {
    fakeFetch({
      ...ANOMALY_REPLIES,
      '/api/maintenance/run?id=R0090': { body: { ...ANOMALY_DETAIL,
        events: [{ event_id: 9, event_time: '2026-11-02T11:00:00', event_type: 'Bearing service', outcome: 'Return to normal operation' }] } },
    })
    renderAt('/maintenance?run=R0090', <MaintenancePage run="R0090" />)
    await screen.findByRole('region', { name: 'Run' })
    expect(screen.getByRole('list', { name: 'Events' })).toHaveTextContent('Bearing service')
    expect(pageWords()).not.toMatch(DEMO_WORDS)
  })
})

describe('Machine Maintenance: the description boxes of the run page (22-Dec)', () => {
  it('no "> Details" links; one toggle at the top shows / hides a box to the right of every chart', async () => {
    renderRun()
    const panel = await screen.findByRole('region', { name: 'Readings over the run' })
    expect(within(panel).queryByRole('button', { name: 'Details' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Details' })).toBeNull()
    expect(within(panel).queryAllByRole('note')).toHaveLength(0) // hidden by default: the charts take the full width
    expect(panel.querySelectorAll('[data-chart-note]')).toHaveLength(READING_CHARTS.length)
    // the toggle sits at the top, in the path row
    const toggle = screen.getByRole('button', { name: 'Show details' })
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getAllByRole('button', { name: /Show details|Hide details/ })).toHaveLength(1)
    fireEvent.click(toggle)
    const notes = within(panel).getAllByRole('note')
    expect(notes).toHaveLength(READING_CHARTS.length) // every chart, together
    const wear = panel.querySelector('[data-chart-box="wear"]') as HTMLElement
    expect(within(wear).getByRole('heading', { name: 'Tool wear (min)' })).toBeInTheDocument()
    expect(within(wear).getByRole('note')).toHaveTextContent('Minutes the tool has cut.')
    expect(within(panel.querySelector('[data-chart-box="probability"]') as HTMLElement).getByRole('note'))
      .toHaveTextContent('Click a chart to pick one.')
    for (const note of notes) expect(note.querySelectorAll('p').length).toBeLessThanOrEqual(3) // short: 2-3 lines
    fireEvent.click(screen.getByRole('button', { name: 'Hide details' }))
    await waitFor(() => expect(within(panel).queryAllByRole('note')).toHaveLength(0))
    expect(screen.getByRole('button', { name: 'Show details' })).toHaveAttribute('aria-pressed', 'false')
    expect(pageWords()).not.toMatch(DEMO_WORDS)
  })
})
