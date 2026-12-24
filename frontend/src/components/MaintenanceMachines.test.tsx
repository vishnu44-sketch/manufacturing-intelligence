// 22-Dec (owner, both machine types): the Machines flow of Machine Maintenance - "Machines" with the Turning centre and the
// Machining Centre cards, a type's machines, a machine's categories (Normal first, then the fault types by runs), a
// category's top 3 runs as the parts they made, "Show more" adding 5 a click, a run opening the run page, the failure
// forecast (newer vs older; one usable machine alone) with its description box behind the page's one toggle. No
// Alarms tab, no "Two models" section, no data-source words. 22-Dec (owner): no "Or start from a product" section; the
// cards' health rings and status dots, the numbers counting up, the machine tiles' rings and sparklines, the category
// bars with their icons and the runs' coloured edges - all still and complete without motion. ECharts and fetch are fakes.
// 23-Dec (owner): one page per step - Machines, a type, a machine, a category - each on its own address with Back and
// a path; a chip jumps straight to its machine; the pages slide (forward / back), and change at once without motion.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { readColours } from '../charts/chartOption'
import { forecastLabel, forecastOption, forecastPeriods } from '../charts/maintenanceForecastOption'
import { parseRoute } from '../router'
import { charts } from '../test/fakeEcharts'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA } from '../test/render'
import { MACHINES, MACHINES_OVERVIEW, MACHINE_RUN_REPLIES, RUNS_URL } from '../test/maintenanceMachinesReplies'
import { withAnomaly } from '../test/maintenanceReplies'
import { HIGH_PROBABILITY, RUNS_FIRST, RUNS_MORE, machineShortName, machinesSummary, runEdge, runSteps } from './MaintenanceMachines'
import { healthLevel, healthSteps, healthyShare } from './maintenanceVisuals'
import { maintenancePath } from './maintenanceData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

afterEach(() => {
  charts.length = 0
})

type Option = Record<string, any>

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/maintenance': { body: withAnomaly(MACHINES_OVERVIEW) }, // the reply still carries the alarm keys: never shown
  '/api/maintenance/machines': { body: MACHINES },
  ...MACHINE_RUN_REPLIES,
}

const BANNED = /\b(demo|simulated|simulation|synthetic|sample data|generated|real data)\b/i

function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

const where = () => window.location.pathname + window.location.search

function pageWords(): string {
  const attrs = [...document.querySelectorAll('[aria-label], [title]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}

const typeCard = (key: string) => document.querySelector(`[data-type-card="${key}"]`) as HTMLElement
/** The card's own button (it covers the card; the ring's explanation button is next to it, not inside). */
const openCard = (card: HTMLElement) => fireEvent.click(card.querySelector('[data-card-open]')!)
const tip = () => screen.queryByRole('tooltip')
const pages = () => [...document.querySelectorAll('[data-mh-page]')].map((p) => p.getAttribute('data-mh-page'))
const pathBar = () => screen.getByRole('navigation', { name: 'Machine Maintenance path' })
/** The path's steps: [text, link or null (the page itself)]. */
const crumbs = () => [...pathBar().querySelectorAll('a, [aria-current="page"]')]
  .map((el) => [el.textContent, el.getAttribute('href')])
const backButton = () => screen.getByRole('button', { name: 'Back' })

/** One run of MC03 (the run page after a category's run). */
const RUN_R0006 = {
  run: { run_id: 'R0006', machine_id: 'MC03', machine_name: 'Machining Centre VMC-03', product_code: 'FG01484',
    product_description: 'Gear pump GP-120', part: { code: 'MC-HS-6', name: 'Machined housing 6' },
    run_start: '2026-07-16T06:00:00', run_end: '2026-07-16T14:00:00', readings: 0,
    flagged_readings: 0, first_flag_time: null, max_fault_probability: 0.99, in_test: false, flagged_types: [] },
  readings: [], events: [], error: null,
}

/** Lets the numbers count: the browser allows motion, and the animation frames run when the test says so. */
function controlledMotion() {
  const had = { matchMedia: window.matchMedia, raf: window.requestAnimationFrame, caf: window.cancelAnimationFrame }
  let waiting: FrameRequestCallback[] = []
  window.matchMedia = ((query: string) => ({ matches: !query.includes('reduce'), media: query, addEventListener: () => {},
    removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} })) as unknown as typeof window.matchMedia
  window.requestAnimationFrame = (cb) => { waiting.push(cb); return waiting.length }
  window.cancelAnimationFrame = () => {}
  return {
    frame(time: number) {
      const now = waiting
      waiting = []
      act(() => { for (const cb of now) cb(time) })
    },
    restore() {
      if (had.matchMedia) window.matchMedia = had.matchMedia
      else delete (window as Partial<Window>).matchMedia
      window.requestAnimationFrame = had.raf
      window.cancelAnimationFrame = had.caf
    },
  }
}

describe('Machines flow: 1. the Machines page', () => {
  it('only the two big cards with their KPIs and chips; no Back; no Alarms tab, no models section, no tabs', async () => {
    openApp('/maintenance')
    const types = await screen.findByRole('list', { name: 'Machine types' })
    const cards = [...types.querySelectorAll<HTMLElement>('[data-type-card]')]
    expect(cards.map((c) => c.getAttribute('data-type-card'))).toEqual(['turning', 'machining'])
    expect(pages()).toEqual(['types'])
    expect(typeCard('turning').closest('.mm-big')).not.toBeNull() // tall, shorter than the screen (the chips in view)
    expect(typeCard('turning')).toHaveTextContent('Turning centre')
    expect(typeCard('turning').querySelector('[data-kpi="machines"]')).toHaveTextContent('2')
    expect(typeCard('turning').querySelector('[data-kpi="runs"]')).toHaveTextContent('52')
    expect(typeCard('turning').querySelector('[data-kpi="flagged"]')).toHaveTextContent('25')
    expect(typeCard('machining')).toHaveTextContent('Machining Centre')
    expect(typeCard('machining').querySelector('[data-kpi="runs"]')).toHaveTextContent('46')
    expect(screen.getByRole('heading', { name: 'Machines' })).toBeInTheDocument()
    // the first page: no Back and no path; nothing of the next steps
    expect(screen.queryByRole('button', { name: 'Back' })).toBeNull()
    expect(screen.queryByRole('navigation', { name: 'Machine Maintenance path' })).toBeNull()
    expect(document.querySelector('[data-machine-card]')).toBeNull()
    expect(screen.queryByRole('list', { name: 'Categories' })).toBeNull()
    // gone: the Alarms tab, the two models, the limits, the old turning box
    expect(screen.queryByText(/Alarms/)).toBeNull()
    expect(screen.queryByRole('group', { name: 'Machine Maintenance view' })).toBeNull()
    expect(document.querySelector('[data-tab]')).toBeNull()
    expect(screen.queryByText(/Two models/)).toBeNull()
    expect(screen.queryByText(/Isolation Forest|Random Forest/i)).toBeNull()
    expect(screen.queryByText(/Limits and how/)).toBeNull()
    expect(document.querySelector('[data-turning-box]')).toBeNull()
    expect(screen.queryByText(/Or start from a product/)).toBeNull()
    expect(screen.queryByRole('list', { name: 'Products' })).toBeNull()
    expect(screen.queryByRole('searchbox')).toBeNull()
    expect(document.querySelector('[data-product]')).toBeNull()
    // the health ring: the share of healthy runs (52 runs, 25 flagged -> 52 %; 46 / 25 -> 46 %), in the middle too
    expect(within(typeCard('turning')).getByRole('img', { name: 'Healthy runs 52%' })).toHaveTextContent('52%')
    expect(within(typeCard('machining')).getByRole('img', { name: 'Healthy runs 46%' })).toHaveTextContent('46%')
    // the status dot: amber (watch) at 50 - 74 % healthy, orange (needs care) under 50 %
    expect(typeCard('turning').querySelector('[data-status]')).toHaveAttribute('data-status', 'watch')
    expect(typeCard('turning').querySelector('[data-status]')).toHaveTextContent('Watch')
    expect(typeCard('machining').querySelector('[data-status]')).toHaveAttribute('data-status', 'act')
    expect(typeCard('machining').querySelector('[data-status]')).toHaveTextContent('Needs care')
    // the icons: a gear and a spindle; without motion nothing turns, pulses or fills
    expect(typeCard('turning').querySelector('[data-type-icon="turning"]')).not.toHaveClass('mm-gear')
    expect(document.querySelector('[data-machines-flow]')).not.toHaveClass('mm-moves')
    expect(document.querySelector('.mm-ring-fill')).toBeNull()
    expect(pageWords()).not.toMatch(BANNED)
    expect(pageWords()).not.toMatch(/CNC lathe/i)
  })

  it('each card shows its machines as chips (short name, health dot, healthy %); a chip jumps straight to the machine page', async () => {
    openApp('/maintenance')
    const turning = await screen.findByRole('list', { name: 'Turning centre machine maintenance' })
    const chips = within(turning).getAllByRole('button')
    expect(chips.map((c) => c.getAttribute('data-machine-chip'))).toEqual(['MC01', 'MC02'])
    // MC01: 25 runs, 11 flagged -> 56 % (watch); MC02: 27 / 14 -> 48 % (act)
    expect(chips.map((c) => c.textContent)).toEqual(['L-0156%', 'L-0248%'])
    expect(chips.map((c) => c.getAttribute('data-level'))).toEqual(['watch', 'act'])
    const machining = screen.getByRole('list', { name: 'Machining Centre machine maintenance' })
    expect(within(machining).getAllByRole('button').map((c) => c.textContent)).toEqual(['VMC-0343%', 'VMC-0448%'])
    expect(typeCard('turning').contains(chips[0])).toBe(false) // the chips are not inside the card's own button

    fireEvent.click(within(machining).getByRole('button', { name: 'VMC-03 43%' }))
    expect(where()).toBe('/maintenance?machine=MC03')
    expect(await screen.findByRole('list', { name: 'Categories' })).toBeInTheDocument()
    // only the machine page: no type cards, no machine cards of the type page
    expect(pages()).toEqual(['machine'])
    expect(screen.queryByRole('list', { name: 'Machine types' })).toBeNull()
    expect(document.querySelector('[data-machine-card]')).toBeNull()
    expect(crumbs()).toEqual([['Machines', '/maintenance'], ['Machining Centre', '/maintenance?type=machining'], ['VMC-03', null]])
    // Back: one step up - the type page (the page before was Machines, so a new visit, not the browser's Back)
    fireEvent.click(backButton())
    expect(where()).toBe('/maintenance?type=machining')
    expect(await screen.findByRole('list', { name: 'Machining Centre machines' })).toBeInTheDocument()
    expect(pages()).toEqual(['type'])
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('the short name of a machine: the name without its type, else the machine id', () => {
    expect(machineShortName({ machine_id: 'MC01', machine_name: 'Turning centre L-01', machine_type: 'Turning centre' }, 'Turning centre')).toBe('L-01')
    expect(machineShortName({ machine_id: 'MC03', machine_name: 'Machining Centre VMC-03', machine_type: 'Vertical machining centre' }, 'Machining Centre')).toBe('VMC-03')
    expect(machineShortName({ machine_id: 'MC09', machine_name: 'CNC Lathe 1', machine_type: 'Milling' }, 'Turning centre')).toBe('MC09')
  })
})

describe('Machines flow: 2. a type page', () => {
  it('a card opens its type page: only its machines as big cards and the forecast; Back is the browser\'s Back', async () => {
    openApp('/maintenance')
    fireEvent.click(await screen.findByRole('button', { name: 'Machining Centre' }))
    expect(where()).toBe('/maintenance?type=machining')
    const machines = await screen.findByRole('list', { name: 'Machining Centre machines' })
    expect(pages()).toEqual(['type'])
    expect(screen.queryByRole('list', { name: 'Machine types' })).toBeNull() // the Machines cards are gone
    expect(document.querySelector('[data-type-card]')).toBeNull()
    expect(screen.getByRole('heading', { level: 2, name: 'Machining Centre' })).toBeInTheDocument()
    expect(crumbs()).toEqual([['Machines', '/maintenance'], ['Machining Centre', null]])
    const cards = [...machines.querySelectorAll<HTMLElement>('[data-machine-card]')]
    expect(cards.map((c) => c.getAttribute('data-machine-card'))).toEqual(['MC03', 'MC04'])
    expect(cards[0]).toHaveTextContent('Machining Centre VMC-03')
    expect(cards[0]).toHaveTextContent('MC03 (older)')
    expect(cards[0].querySelector('[data-status]')).toHaveAttribute('data-status', 'act')
    expect(cards[0].querySelector('[data-kpi="runs"]')).toHaveTextContent('21')
    expect(cards[0].querySelector('[data-kpi="flagged"]')).toHaveTextContent('12')
    // each machine card: its own ring (21 runs, 12 flagged -> 43 %) and a sparkline of its flagged runs per 14 days
    expect(within(cards[0]).getByRole('img', { name: 'Healthy runs 43%' })).toBeInTheDocument()
    const spark = within(cards[0]).getByRole('img', { name: 'Flagged runs per 14 days, 12-Oct to 23-Nov: 1, 2, 1, 0' })
    expect(spark.querySelector('[data-spark-line]')?.getAttribute('d')?.split('L')).toHaveLength(4)
    expect(cards[0]).toHaveTextContent('Flagged runs per 14 days, last 6 months')
    // the forecast of the type under its machines, its toggle in the page's bar
    expect(screen.getByRole('region', { name: 'Failure forecast' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show details' })).toBeInTheDocument()

    // Back: the page before was Machines (the parent) - the browser's Back
    const back = vi.spyOn(window.history, 'back')
    fireEvent.click(backButton())
    expect(back).toHaveBeenCalledTimes(1)
    await waitFor(() => expect(where()).toBe('/maintenance'))
    expect(await screen.findByRole('list', { name: 'Machine types' })).toBeInTheDocument()
    expect(pages()).toEqual(['types'])

    // a machine card opens the machine page
    openCard(typeCard('turning'))
    fireEvent.click(await screen.findByRole('button', { name: 'Turning centre L-02' }))
    expect(where()).toBe('/maintenance?machine=MC02')
    expect(await screen.findByRole('list', { name: 'Categories' })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Turning centre machines' })).toBeNull()
  })
})

describe('Machines flow: 3. a machine page', () => {
  it('its categories as cards (icon, run count, share bar), Normal first; a card opens the category page', async () => {
    openApp('/maintenance?machine=MC03')
    const categories = await screen.findByRole('list', { name: 'Categories' })
    expect(pages()).toEqual(['machine'])
    expect(screen.getByRole('heading', { level: 2, name: 'Machining Centre VMC-03' })).toBeInTheDocument()
    const cards = within(categories).getAllByRole('button')
    expect(cards.map((c) => c.getAttribute('data-category'))).toEqual(['normal', 'power', 'heat_dissipation', 'overstrain'])
    expect(cards.map((c) => c.textContent)).toEqual(['Normal2runs10%', 'Power9runs43%', 'Heat dissipation3runs14%', 'Overstrain1run5%'])
    expect(cards.map((c) => c.querySelector('[data-category-icon] svg')?.getAttribute('class'))).toEqual([
      expect.stringContaining('lucide-circle-check'), expect.stringContaining('lucide-zap'),
      expect.stringContaining('lucide-thermometer'), expect.stringContaining('lucide-dumbbell')])
    // the bar: the share of the machine's 21 runs (no growing without motion)
    expect(cards.map((c) => c.querySelector('[data-category-bar]')?.getAttribute('data-category-bar'))).toEqual(['9.5', '42.9', '14.3', '4.8'])
    expect((cards[1].querySelector('[data-category-bar]') as HTMLElement).style.width).toBe('42.9%')
    expect(screen.queryByText('Tool wear')).toBeNull() // no runs: not shown
    expect(screen.queryByRole('list', { name: 'Runs' })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Failure forecast' })).toBeNull() // the forecast is on the type page
    expect(screen.queryByRole('button', { name: 'Show details' })).toBeNull()

    fireEvent.click(within(categories).getByRole('button', { name: /Heat dissipation/ }))
    expect(where()).toBe('/maintenance?machine=MC03&category=heat_dissipation')
    expect(await screen.findByRole('region', { name: 'Heat dissipation runs' })).toBeInTheDocument()
    expect(pages()).toEqual(['category'])
    expect(screen.queryByRole('list', { name: 'Categories' })).toBeNull()
  })

  it('an unknown machine says so, with Back to Machines', async () => {
    openApp('/maintenance?machine=MC09')
    expect(await screen.findByText('Data unavailable: there is no machine MC09.')).toBeInTheDocument()
    expect(crumbs()).toEqual([['Machines', '/maintenance'], ['MC09', null]])
    fireEvent.click(backButton())
    expect(where()).toBe('/maintenance')
  })
})

describe('Machines flow: 4. a category page', () => {
  it('the address round-trips: opened directly it shows the path, the top 3 runs, then 5 more a click; a run opens its page', async () => {
    const fetch = openApp('/maintenance?machine=MC03&category=power', {
      ...REPLIES, '/api/maintenance/run?id=R0006': { body: RUN_R0006 },
    })
    const section = await screen.findByRole('region', { name: 'Power runs' })
    expect(pages()).toEqual(['category'])
    expect(screen.getByRole('heading', { level: 2, name: 'Power' })).toBeInTheDocument()
    expect(crumbs()).toEqual([['Machines', '/maintenance'], ['Machining Centre', '/maintenance?type=machining'],
      ['VMC-03', '/maintenance?machine=MC03'], ['Power', null]])
    let runs = await within(section).findByRole('list', { name: 'Runs' })
    expect(within(runs).getAllByRole('link')).toHaveLength(RUNS_FIRST)
    const first = within(runs).getAllByRole('link')[0]
    expect(first).toHaveAttribute('href', '/maintenance?run=R0006&category=power')
    expect(first).toHaveTextContent('Machined housing 6')       // the part
    expect(first).toHaveTextContent('Run R0006 · MC-HS-6')
    expect(first).not.toHaveTextContent('FG01484')               // never the finished product
    expect(first.querySelector('[data-run-indicator]')).toHaveTextContent('9 flagged')
    expect(first.querySelector('[data-run-indicator]')).toHaveTextContent('99%')
    expect(first).toHaveAttribute('data-edge', 'orange') // a fault run at 99 %: an orange left edge
    expect(callsTo(fetch, RUNS_URL('MC03', 'power', 0, 3), 'GET')).toHaveLength(1)

    fireEvent.click(within(section).getByRole('button', { name: /Show more/ }))
    await waitFor(() => expect(within(runs).getAllByRole('link')).toHaveLength(RUNS_FIRST + RUNS_MORE))
    expect(callsTo(fetch, RUNS_URL('MC03', 'power', 3, 5), 'GET')).toHaveLength(1)
    expect(runs).toHaveTextContent('Part unavailable')
    expect(within(runs).getAllByRole('link').map((a) => a.getAttribute('data-edge')))
      .toEqual([...Array(6).fill('orange'), 'amber', 'amber'])
    expect(within(section).getByRole('button', { name: /Show more/ })).toHaveTextContent('Show more (1 of 1)')
    fireEvent.click(within(section).getByRole('button', { name: /Show more/ }))
    await waitFor(() => expect(within(runs).getAllByRole('link')).toHaveLength(9))
    expect(within(section).queryByRole('button', { name: /Show more/ })).toBeNull() // none left

    // a run opens the run page; its path: Machines > the type > the machine > the category > the run
    fireEvent.click(first)
    expect(where()).toBe('/maintenance?run=R0006&category=power')
    const header = await screen.findByRole('region', { name: 'Run' })
    expect(within(header).getByText('Part').nextElementSibling).toHaveTextContent(/^Machined housing 6$/) // the name of the row
    expect(pageWords()).not.toMatch(/MC-HS-6|FG01484|Gear pump/) // its name only: no part code, no product
    await waitFor(() => expect(crumbs()).toEqual([['Machines', '/maintenance'], ['Machining Centre', '/maintenance?type=machining'],
      ['VMC-03', '/maintenance?machine=MC03'], ['Power', '/maintenance?machine=MC03&category=power'], ['Run R0006', null]]))
    // Back: the page before was the category page - the browser's Back, to its runs again
    fireEvent.click(backButton())
    await waitFor(() => expect(where()).toBe('/maintenance?machine=MC03&category=power'))
    runs = await within(await screen.findByRole('region', { name: 'Power runs' })).findByRole('list', { name: 'Runs' })
    expect(within(runs).getAllByRole('link')).toHaveLength(RUNS_FIRST)
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('Normal: the most recent first, no flags; the path steps go to their pages; Back goes to the machine', async () => {
    openApp('/maintenance?machine=MC03&category=normal')
    const normal = await screen.findByRole('region', { name: 'Normal runs' })
    const runs = await within(normal).findByRole('list', { name: 'Runs' })
    expect(within(runs).getAllByRole('link').map((a) => a.getAttribute('data-run'))).toEqual(['R0019', 'R0015'])
    expect(runs).toHaveTextContent('No flags')
    expect(within(runs).getAllByRole('link').every((a) => a.getAttribute('data-edge') === 'green')).toBe(true)
    expect(within(normal).queryByRole('button', { name: /Show more/ })).toBeNull()
    expect(screen.getByText('Most recent first')).toBeInTheDocument()

    // Back: opened directly (no page before it here) - a new visit to the machine page
    fireEvent.click(backButton())
    expect(where()).toBe('/maintenance?machine=MC03')
    expect(await screen.findByRole('list', { name: 'Categories' })).toBeInTheDocument()
    // a path step: the type page
    fireEvent.click(within(pathBar()).getByRole('link', { name: 'Machining Centre' }))
    expect(where()).toBe('/maintenance?type=machining')
    expect(await screen.findByRole('list', { name: 'Machining Centre machines' })).toBeInTheDocument()
    fireEvent.click(within(pathBar()).getByRole('link', { name: 'Machines' }))
    expect(where()).toBe('/maintenance')
    expect(await screen.findByRole('list', { name: 'Machine types' })).toBeInTheDocument()
  })

  it('the browser\'s Back and Forward move between the pages', async () => {
    openApp('/maintenance')
    fireEvent.click(await screen.findByRole('button', { name: 'Turning centre' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Turning centre L-01' }))
    fireEvent.click(within(await screen.findByRole('list', { name: 'Categories' })).getByRole('button', { name: /Power/ }))
    expect(where()).toBe('/maintenance?machine=MC01&category=power')
    act(() => window.history.back())
    await waitFor(() => expect(where()).toBe('/maintenance?machine=MC01'))
    expect(await screen.findByRole('list', { name: 'Categories' })).toBeInTheDocument()
    act(() => window.history.back())
    await waitFor(() => expect(where()).toBe('/maintenance?type=turning'))
    expect(await screen.findByRole('list', { name: 'Turning centre machines' })).toBeInTheDocument()
    act(() => window.history.forward())
    await waitFor(() => expect(where()).toBe('/maintenance?machine=MC01'))
    expect(await screen.findByRole('list', { name: 'Categories' })).toBeInTheDocument()
  })

  it('a failed page of runs shows the server text with Try again', async () => {
    openApp('/maintenance?machine=MC03&category=power', {
      ...REPLIES, [RUNS_URL('MC03', 'power', 0, 3)]: { status: 503, body: { detail: 'MySQL is down' } },
    })
    const section = await screen.findByRole('region', { name: 'Power runs' })
    expect(await within(section).findByRole('alert')).toHaveTextContent('MySQL is down')
  })

  it('the run page\'s path: as far as the machines reply knows the run\'s machine', () => {
    const run = { machine_id: 'MC03', machine_name: 'Machining Centre VMC-03' }
    expect(runSteps(MACHINES, run, 'power', 'R0006')).toEqual({
      parent: '/maintenance?machine=MC03&category=power',
      crumbs: [{ label: 'Machines', to: '/maintenance' }, { label: 'Machining Centre', to: '/maintenance?type=machining' },
        { label: 'VMC-03', to: '/maintenance?machine=MC03' }, { label: 'Power', to: '/maintenance?machine=MC03&category=power' },
        { label: 'Run R0006' }],
    })
    // no category (or one the machine has no runs of): the machine is the step before
    expect(runSteps(MACHINES, run, 'tool_wear', 'R0006').parent).toBe('/maintenance?machine=MC03')
    // no machines reply: the machine's name
    expect(runSteps(null, run, 'power', 'R0006')).toEqual({
      parent: '/maintenance?machine=MC03',
      crumbs: [{ label: 'Machines', to: '/maintenance' }, { label: 'Machining Centre VMC-03', to: '/maintenance?machine=MC03' },
        { label: 'Run R0006' }],
    })
    expect(runSteps(MACHINES, undefined, '', 'R0006')).toEqual({
      parent: '/maintenance', crumbs: [{ label: 'Machines', to: '/maintenance' }, { label: 'Run R0006' }],
    })
  })
})

describe('Machines flow: the motion', () => {
  it('with motion: the numbers count up from 0 and end on the exact value; the ring fills, the dot pulses, the icons turn', async () => {
    const motion = controlledMotion()
    try {
      openApp('/maintenance')
      await screen.findByRole('list', { name: 'Machine types' })
      const runs = typeCard('turning').querySelector('[data-kpi="runs"]') as HTMLElement
      expect(runs.querySelector('[aria-hidden="true"]')).toHaveTextContent(/^0$/) // starts at 0
      expect(runs.querySelector('.sr-only')).toHaveTextContent('52')             // screen readers get the value
      motion.frame(0)
      motion.frame(500)
      const half = Number(runs.querySelector('[aria-hidden="true"]')?.textContent)
      expect(half).toBeGreaterThan(0)
      expect(half).toBeLessThan(52)
      motion.frame(5000)
      expect(runs).toHaveTextContent(/^Runs52$/)
      expect(typeCard('machining').querySelector('[data-kpi="flagged"]')).toHaveTextContent(/^Flagged25$/)
      expect(within(typeCard('turning')).getByRole('img', { name: 'Healthy runs 52%' })).toHaveTextContent('52%')
      expect(document.querySelector('[data-machines-flow]')).toHaveClass('mm-moves')
      expect(typeCard('turning').querySelector('[data-ring-fill]')).toHaveClass('mm-ring-fill')
      expect(typeCard('turning').querySelector('[data-status]')!.innerHTML).not.toMatch(/mm-|animate-/) // 23-Dec: the status dot is still
      expect(typeCard('turning').querySelector('[data-type-icon="turning"]')).toHaveClass('mm-gear')
      expect(typeCard('machining').querySelector('[data-type-icon="machining"]')).toHaveClass('mm-spindle')
    } finally {
      motion.restore()
    }
  })

  it('with motion: a new page slides in forward, Back slides the other way', async () => {
    const motion = controlledMotion()
    try {
      openApp('/maintenance')
      await screen.findByRole('list', { name: 'Machine types' })
      const flow = document.querySelector('[data-machines-flow]') as HTMLElement
      expect(flow).toHaveAttribute('data-dir', 'forward')
      openCard(typeCard('turning'))
      expect(where()).toBe('/maintenance?type=turning')
      expect(await screen.findByRole('list', { name: 'Turning centre machines' })).toBeInTheDocument()
      expect(flow).toHaveAttribute('data-dir', 'forward')
      fireEvent.click(backButton())
      await waitFor(() => expect(where()).toBe('/maintenance'))
      await waitFor(() => expect(flow).toHaveAttribute('data-dir', 'back'))
      expect(document.querySelector('[data-mh-page="types"]')).toBeInTheDocument()
    } finally {
      motion.restore()
    }
  })

  it('without motion: the page changes at once - one page on screen, no slide wrapper, no delay', async () => {
    openApp('/maintenance')
    await screen.findByRole('list', { name: 'Machine types' })
    openCard(typeCard('machining'))
    // at once, in the same tick: only the new page, drawn still
    expect(pages()).toEqual(['type'])
    const page = document.querySelector('[data-mh-page]') as HTMLElement
    expect(page.getAttribute('style')).toBeNull()
    expect(screen.getByRole('list', { name: 'Machining Centre machines' })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Machine types' })).toBeNull()
  })

  it('the health levels, the healthy share and the run edges', () => {
    expect(healthyShare(52, 25)).toBe(52)
    expect(healthyShare(0, 0)).toBeNull()
    expect(healthyShare(10, 12)).toBe(0)
    expect([healthLevel(75), healthLevel(74), healthLevel(50), healthLevel(49), healthLevel(null)])
      .toEqual(['good', 'watch', 'watch', 'act', 'watch'])
    expect(runEdge({ max_probability: HIGH_PROBABILITY }, false)).toBe('orange')
    expect(runEdge({ max_probability: 0.79 }, false)).toBe('amber')
    expect(runEdge({ max_probability: null }, false)).toBe('amber')
    expect(runEdge({ max_probability: 0.99 }, true)).toBe('green')
  })
})

describe('Machines flow: what a health percentage means (23-Dec)', () => {
  const RULE = ['75% and aboveHealthy', '50-74%Watch', 'Below 50%Needs care']
  const rule = () => [...tip()!.querySelectorAll('[data-rule]')].map((r) => r.textContent)
  const now = () => tip()!.querySelector('[data-now]')?.getAttribute('data-rule')
  const ring = (name: string) => screen.getByRole('button', { name })

  it('an arrow and one short line next to each big ring, always there', async () => {
    openApp('/maintenance')
    await screen.findByRole('list', { name: 'Machine types' })
    const lines = [...document.querySelectorAll('[data-health-callout]')]
    expect(lines.map((l) => l.textContent)).toEqual(['52% of runs were normal', '46% of runs were normal'])
    expect(lines.every((l) => l.querySelector('[data-callout-arrow]'))).toBe(true)
    expect(tip()).toBeNull() // the calculation only on demand
  })

  it('mouse over a ring: how it is worked out, with that card\'s own numbers; leaving closes it', async () => {
    openApp('/maintenance')
    await screen.findByRole('list', { name: 'Machine types' })
    const turning = ring('Turning centre: 52% of runs were normal')
    fireEvent.pointerEnter(turning)
    let box = await screen.findByRole('tooltip')
    expect(box).toHaveTextContent('Normal runs ÷ all runs')
    expect(box).toHaveTextContent('52 runs − 25 flagged = 27 normal')
    expect(box).toHaveTextContent('27 ÷ 52 = 52%')
    expect(rule()).toEqual(RULE)
    expect(now()).toBe('watch')
    fireEvent.pointerLeave(turning)
    await waitFor(() => expect(tip()).toBeNull())

    fireEvent.pointerEnter(ring('Machining Centre: 46% of runs were normal'))
    box = await screen.findByRole('tooltip')
    expect(box).toHaveTextContent('46 runs − 25 flagged = 21 normal')
    expect(box).toHaveTextContent('21 ÷ 46 = 46%')
    expect(now()).toBe('act')
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('keyboard focus opens it, Escape closes it, Enter opens it again; screen readers get the same words', async () => {
    openApp('/maintenance')
    await screen.findByRole('list', { name: 'Machine types' })
    const turning = ring('Turning centre: 52% of runs were normal')
    expect(turning).toHaveAccessibleDescription(
      'Normal runs ÷ all runs. 52 runs − 25 flagged = 27 normal. 27 ÷ 52 = 52%. 75% and above: green, Healthy. '
      + '50-74%: amber, Watch. Below 50%: orange, Needs care.')
    act(() => turning.focus())
    expect(tip()).toHaveTextContent('27 ÷ 52 = 52%')
    expect(turning).toHaveFocus()
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    await waitFor(() => expect(tip()).toBeNull())
    expect(turning).toHaveFocus()
    fireEvent.click(turning, { detail: 0 }) // Enter
    expect(tip()).not.toBeNull()
    expect(where()).toBe('/maintenance') // it explains, the card stays
    act(() => turning.blur())
    await waitFor(() => expect(tip()).toBeNull())
  })

  it('a tap opens and closes it; a mouse click on the ring opens the type page like the rest of the card', async () => {
    openApp('/maintenance')
    await screen.findByRole('list', { name: 'Machine types' })
    const turning = ring('Turning centre: 52% of runs were normal')
    const press = (pointerType: string) => {
      const down = new Event('pointerdown', { bubbles: true })
      Object.defineProperty(down, 'pointerType', { value: pointerType })
      fireEvent(turning, down)
      act(() => turning.focus())
      fireEvent.click(turning, { detail: 1 })
    }
    press('touch')
    expect(tip()).toHaveTextContent('27 ÷ 52 = 52%')
    expect(where()).toBe('/maintenance')
    press('touch')
    await waitFor(() => expect(tip()).toBeNull())
    press('mouse')
    expect(where()).toBe('/maintenance?type=turning')
  })

  it('no button inside a button; the card\'s own button still opens the type page', async () => {
    openApp('/maintenance')
    await screen.findByRole('list', { name: 'Machine types' })
    expect(document.querySelector('button button, a button, button a')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Turning centre' }))
    expect(where()).toBe('/maintenance?type=turning')
    await screen.findByRole('list', { name: 'Turning centre machines' })
    expect(document.querySelector('button button, a button, button a')).toBeNull()
  })

  it('a machine chip and a machine card\'s ring explain their own numbers', async () => {
    openApp('/maintenance')
    const chip = await screen.findByRole('button', { name: 'VMC-03 43%' })
    act(() => chip.focus())
    expect(tip()).toHaveTextContent('Machining Centre VMC-03')
    expect(tip()).toHaveTextContent('21 runs − 12 flagged = 9 normal')
    expect(tip()).toHaveTextContent('9 ÷ 21 = 43%')
    act(() => chip.blur())
    openCard(typeCard('turning'))
    fireEvent.pointerEnter(await screen.findByRole('button', { name: 'Turning centre L-01: 56% of runs were normal' }))
    expect(await screen.findByRole('tooltip')).toHaveTextContent('25 runs − 11 flagged = 14 normal')
    expect(tip()).toHaveTextContent('14 ÷ 25 = 56%')
    expect(document.querySelector('[data-health-callout]')).toBeNull() // no arrow on the machine cards
  })

  it('no runs yet: says so, no percentage and no division', async () => {
    const [turning, machining] = MACHINES.types
    const idle = { ...turning, runs: 0, flagged_runs: 0, machines: [{ ...turning.machines[0], runs: 0, flagged_runs: 0 }] }
    openApp('/maintenance', { ...REPLIES, '/api/maintenance/machines': { body: { ...MACHINES, types: [idle, machining] } } })
    await screen.findByRole('list', { name: 'Machine types' })
    expect(typeCard('turning').querySelector('[data-health-callout]')).toHaveTextContent(/^No runs yet$/)
    act(() => ring('Turning centre: No runs yet').focus())
    expect(tip()).toHaveTextContent('No runs yet, so there is no percentage.')
    expect(tip()).not.toHaveTextContent(/÷|NaN|%/)
    expect(healthSteps(1, 0)).toEqual(['Normal runs ÷ all runs', '1 run − 0 flagged = 1 normal', '1 ÷ 1 = 100%'])
    expect(healthSteps(0, 0)).toEqual(['No runs yet, so there is no percentage.'])
  })
})

describe('Machines flow: the forecast of the machine type', () => {
  it('a turning centre: newer vs older in one chart on its type page, its description box behind the one toggle', async () => {
    openApp('/maintenance?type=turning')
    const panel = await screen.findByRole('region', { name: 'Failure forecast' })
    expect(within(panel).getByRole('heading', { name: 'Turning centre · Failure forecast: newer vs older' })).toBeInTheDocument()
    expect(panel.querySelector('[data-forecast-tile="MC01"]')).toHaveTextContent('MC01 (newer) · Next 14 days4.7%of runs flagged · 07-Dec – 20-Dec')
    expect(panel.querySelector('[data-forecast-tile="MC02"]')).toHaveTextContent('MC02 (older) · Next 14 days2.7%of runs flagged · 07-Dec – 20-Dec')
    let option: Option | undefined
    await waitFor(() => {
      option = charts.filter((c) => !c.disposed && c.option).reverse().find((c) => c.dom.closest('[data-forecast-chart="forecast"]'))?.option as Option
      expect(option).toBeTruthy()
    }, { timeout: 8000 })
    expect(option!.series.map((s: Option) => s.name)).toEqual(['MC01 (newer)', 'MC01 (newer)', 'MC02 (older)', 'MC02 (older)'])
    expect(option!.series[1].lineStyle.type).toBe('dashed')

    // the details: hidden by default (the chart takes the full width), one toggle shows / hides the box
    expect(within(panel).queryByRole('note')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Details' })).toBeNull() // no "> Details" links any more
    const toggle = screen.getByRole('button', { name: 'Show details' })
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(toggle)
    expect(screen.getByRole('button', { name: 'Hide details' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(panel).getByRole('note')).toHaveTextContent('Share of runs flagged, per 14 days.')
    expect(within(panel).getByRole('note')).toHaveTextContent('Same count as the machine card: flagged runs out of all runs.')
    expect(panel).not.toHaveTextContent(/flagged readings|readings flagged/i)
    expect(within(panel).getByRole('note')).toHaveTextContent('Readings up to 06-Dec-2026.')
    expect(panel).toHaveTextContent('Runs flagged per 14 days (%)')
    expect(panel).not.toHaveTextContent(/quarter|trend|demo|simulat|synthetic/i)
    fireEvent.click(screen.getByRole('button', { name: 'Hide details' }))
    await waitFor(() => expect(within(panel).queryByRole('note')).toBeNull())
  })

  it('a machining centre with one usable machine: its forecast alone; no toggle on the start page', async () => {
    openApp('/maintenance')
    await screen.findByRole('list', { name: 'Machine types' })
    expect(screen.queryByRole('button', { name: 'Show details' })).toBeNull() // no chart on screen yet
    openCard(typeCard('machining'))
    const panel = await screen.findByRole('region', { name: 'Failure forecast' })
    expect(within(panel).getByRole('heading', { name: 'Machining Centre · Failure forecast' })).toBeInTheDocument()
    expect(panel.querySelectorAll('[data-forecast-tile]')).toHaveLength(1)
    expect(panel.querySelector('[data-forecast-tile="MC03"]')).toHaveTextContent('MC03 (older) · Next 14 days12%of runs flagged · 07-Dec – 20-Dec')
    expect(screen.getByRole('button', { name: 'Show details' })).toBeInTheDocument()
  })

  it('the chart option: every 14 days in order over the year end, the forecast shaded, a gap where there was no run', () => {
    const turning = MACHINES.types[0].forecast!.series
    expect(forecastPeriods(turning)).toEqual(['2026-10-12', '2026-10-26', '2026-11-09', '2026-11-23', '2026-12-07', '2026-12-21'])
    const option = forecastOption({ series: turning, colours: readColours('light') }) as Option
    expect(option.series[0].markArea.data[0][0].xAxis).toBe('2026-12-07')
    expect(option.xAxis.axisLabel.formatter('2026-10-12')).toBe('12-Oct')
    expect(option.series[2].data).toEqual([4.9, null, 0, 6.3, null, null]) // MC02: no run from 26-Oct - null, not 0
    expect(option.series[2].connectNulls).toBe(false)
    expect(option.series[3].data).toEqual([null, null, null, null, 2.7, 2.7]) // the level ahead, not tied to the last point
    const tip = (period: string, points: Option[]) => option.tooltip.formatter(points.map((p) => ({ axisValue: period, color: '#000', ...p })))
    const gap = tip('2026-10-26', [{ seriesName: 'MC01 (newer)', seriesIndex: 0, value: 0 }, { seriesName: 'MC02 (older)', seriesIndex: 2, value: null }])
    expect(gap).toContain('26-Oct-2026 – 08-Nov-2026')
    expect(gap).toContain('MC02 (older): no run')
    expect(gap).toContain('Share of runs flagged')
    expect(gap).toContain('0 of 2 runs flagged') // MC01 in that block: the card's counting
    const ahead = tip('2026-12-21', [{ seriesName: 'MC01 (newer)', seriesIndex: 1, value: 4.7 }, { seriesName: 'MC02 (older)', seriesIndex: 3, value: 2.7 }])
    expect(ahead).toContain('21-Dec-2026 – 03-Jan-2027')
    expect(ahead).toContain('(forecast)')
    expect(ahead).not.toMatch(/\d of \d runs? flagged/)
    expect(forecastLabel(turning)).toBe('Share of runs flagged per 14 days: MC01 (newer) last 4.2% (23-Nov – 06-Dec), next 14 days 4.7%; '
      + 'MC02 (older) last 6.3% (23-Nov – 06-Dec), next 14 days 2.7%.')
    expect(machinesSummary(MACHINES)[1]).toBe('Turning centre MC02 (older), share of runs flagged per 14 days: 6.3% (1 of 2 runs) in 23-Nov – 06-Dec, '
      + 'usual level next 14 days (07-Dec – 20-Dec) 2.7% (average of the last year, not the day of a fault)')
    expect(option.legend.data.map((d: Option) => d.name)).toEqual(['MC01 (newer)', 'MC02 (older)'])
  })
})

describe('Machines flow: the addresses', () => {
  it('type, machine and category in the address', () => {
    expect(maintenancePath({ type: 'turning' })).toBe('/maintenance?type=turning')
    expect(maintenancePath({ machine: 'MC03', category: 'power' })).toBe('/maintenance?machine=MC03&category=power')
    expect(maintenancePath({ machine: 'MC03', category: '' })).toBe('/maintenance?machine=MC03')
    expect(maintenancePath({ run: 'R0006', category: 'power' })).toBe('/maintenance?run=R0006&category=power')
    expect(parseRoute('/maintenance', '?run=R0006&category=power')).toEqual(
      { kind: 'maintenance', machine: '', product: '', run: 'R0006', type: '', category: 'power' })
    expect(parseRoute('/maintenance', '?machine=MC03&category=Power')).toEqual(
      { kind: 'maintenance', machine: 'MC03', product: '', run: '', type: '', category: 'power' })
    expect(parseRoute('/maintenance', '?type=machining')).toEqual(
      { kind: 'maintenance', machine: '', product: '', run: '', type: 'machining', category: '' })
  })
})
