// 16-Dec: the Manufacturing insights page (/insights?tab=.., every user), against replies in the REAL shape of
// /api/thread/... (test/insightsReplies.ts, made by portal/thread_metrics.py and portal/assumptions.py from the backend
// tests' fixtures): the menu item (under Intelligence, after Order to sale), the tabs in the address, every metric with
// its value, REAL / SYNTHETIC badge and "How it is worked out" (formula, source tables, refresh point), the bounded
// breakdowns, the ranked top delays and overruns, the cost by element with the calibration and the real freight
// BESIDE it, the three-way match and material usage, make or buy with the buy option labelled an assumption, the
// assumptions register with its filters, and the not-generated / failed states. fetch is a fake.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'
import type { ThreadMetrics } from '../insightsTypes'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import {
  ASSUMPTIONS, ASSUMPTIONS_NOT_READY, ASSUMPTIONS_SCRAP, ASSUMPTIONS_SUPPLY, COST_ALL, COST_FG1, COST_ORDER, COST_SERIAL,
  MAKE_OR_BUY, MAKE_OR_BUY_MC1, METRICS, METRICS_FG1, METRICS_NOT_READY,
} from '../test/insightsReplies'
import { ASHA } from '../test/render'
import { insightsPath, insightsTabOf, nameOf } from './insightsData'
import { metricValue } from './InsightsMetrics'

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/thread/metrics': { body: METRICS },
  '/api/thread/metrics?product=FG1': { body: METRICS_FG1 },
  '/api/thread/cost': { body: COST_ALL },
  '/api/thread/cost?product=FG1': { body: COST_FG1 },
  '/api/thread/cost?order=PO-1': { body: COST_ORDER },
  '/api/thread/cost?serial=SN-1-001': { body: COST_SERIAL },
  '/api/thread/make-or-buy': { body: MAKE_OR_BUY },
  '/api/thread/make-or-buy?item=MC1': { body: MAKE_OR_BUY_MC1 },
  '/api/thread/assumptions': { body: ASSUMPTIONS },
  '/api/thread/assumptions?area=Supply': { body: ASSUMPTIONS_SUPPLY },
  '/api/thread/assumptions?q=scrap': { body: ASSUMPTIONS_SCRAP },
}

const where = () => window.location.pathname + window.location.search
const gets = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.filter(([, init]) => (init?.method ?? 'GET') === 'GET').map(([u]) => u)
const card = (key: string) => document.querySelector(`[data-metric="${key}"]`) as HTMLElement
const metric = (key: string) => METRICS.metrics.find((m) => m.key === key)!

function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

describe('Manufacturing insights: the helpers', () => {
  it('writes the address and reads the tab and the values', () => {
    expect(insightsPath()).toBe('/insights?tab=metrics')
    expect(insightsPath({ tab: 'cost', order: 'PO-1', q: ' ' })).toBe('/insights?tab=cost&order=PO-1')
    expect(insightsPath({ tab: 'assumptions', area: 'Supply', module: 'ml/bom_demo.py' })).toBe('/insights?tab=assumptions&area=Supply&module=ml%2Fbom_demo.py')
    expect(insightsTabOf('Make-or-Buy')).toBe('make-or-buy')
    expect(insightsTabOf('nothing')).toBe('metrics')
    expect(nameOf('avg_delay_hours_of_late')).toBe('Average delay hours of late')
    expect(nameOf('value_inr')).toBe('Value INR')
    expect(metricValue({ value: 4480, unit: 'INR' })).toBe('INR 4,480')
    expect(metricValue({ value: 66.67, unit: '%' })).toBe('66.7 %')
    expect(metricValue({ value: 121.77, unit: '% of plan' })).toBe('121.8 % of plan')
    expect(metricValue({ value: null, unit: 'days' })).toBe('-')
  })
})

describe('Manufacturing insights: the metrics', () => {
  it('is in the menu after Order to sale and shows every metric with how it is worked out', async () => {
    const fetch = openApp('/insights?tab=metrics')
    await waitFor(() => expect(document.querySelector('[data-metric="supplier_lead_time"]')).not.toBeNull())

    const menu = within(screen.getByRole('navigation', { name: 'Main menu' }))
    const intelligence = within(menu.getByRole('group', { name: 'Intelligence' })).getAllByRole('link').map((a) => a.textContent)
    expect(intelligence.indexOf('Manufacturing insights')).toBe(intelligence.indexOf('Order to sale') + 1)
    expect(menu.getByRole('link', { name: 'Manufacturing insights' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('heading', { level: 1, name: 'Manufacturing insights' })).toBeInTheDocument()
    expect(document.title).toBe('Manufacturing insights · SS Manufacturing')
    expect(gets(fetch)).toContain('/api/thread/metrics')
    const tabs = within(screen.getByRole('navigation', { name: 'Manufacturing insights views' }))
    expect(tabs.getAllByRole('link').map((a) => a.textContent)).toEqual(['Metrics', 'Cost', 'Make or buy', 'Assumptions'])
    expect(tabs.getByRole('link', { name: 'Metrics' })).toHaveAttribute('aria-current', 'page')

    // the synthetic notice, in the reply's words
    expect(screen.getByRole('note', { name: 'Simulated / synthetic demo data' })).toHaveTextContent(METRICS.note)

    // the cards by section; the ranked lists are not cards
    const sections = [...document.querySelectorAll('[data-section]')].map((s) => (s as HTMLElement).dataset.section)
    expect(sections).toEqual(['supply', 'production', 'quality', 'delivery', 'cost'])
    const cards = [...document.querySelectorAll('[data-metric]')].map((c) => (c as HTMLElement).dataset.metric)
    expect(cards).toHaveLength(14)
    expect(cards).not.toContain('top_delays_product')
    expect(within(document.querySelector('[data-section="supply"]') as HTMLElement).getByText('Supplier lead time')).toBeInTheDocument()

    // EVERY metric: its value, its badge and its formula, source tables and refresh point
    for (const m of METRICS.metrics) {
      const box = (card(m.key) ?? document.querySelector(`[data-ranked="${m.key}"]`)) as HTMLElement
      expect(box).not.toBeNull()
      const how = box.querySelector('[data-how]') as HTMLElement
      expect(within(how).getByText('How it is worked out')).toBeInTheDocument()
      expect(how.querySelector('[data-formula]')).toHaveTextContent(m.formula)
      expect([...how.querySelectorAll('[data-sources] li')].map((li) => li.textContent)).toEqual(m.source_tables)
      expect(how.querySelector('[data-refresh]')).toHaveTextContent(m.refresh_point)
    }
    const lead = card('supplier_lead_time')
    expect(lead.querySelector('[data-metric-value]')).toHaveTextContent('20 days')
    expect(lead).toHaveTextContent('p90 (days)')
    expect(card('cost_variance').querySelector('[data-metric-value]')).toHaveTextContent('INR 1,112')
    expect(card('wip_age')).toHaveTextContent(metric('wip_age').note!)
  })

  it('tells REAL from SYNTHETIC on each metric', async () => {
    openApp('/insights?tab=metrics')
    await waitFor(() => expect(card('shortages')).not.toBeNull())
    // the shortages read the REAL stock and forecast with the synthetic BOM: both marks
    const shortages = card('shortages').querySelector('[data-basis]') as HTMLElement
    expect(metric('shortages').real_or_synthetic).toBe('real + synthetic')
    expect(shortages.dataset.basis).toBe('mixed')
    expect(within(shortages).getByText('REAL')).toBeInTheDocument()
    expect(within(shortages).getByText('SYNTHETIC')).toBeInTheDocument()
    // the scrap rate is synthetic only
    const scrap = card('scrap_rate').querySelector('[data-basis]') as HTMLElement
    expect(scrap.dataset.basis).toBe('synthetic')
    expect(within(scrap).queryByText('REAL')).toBeNull()
    expect(within(scrap).getByText('SYNTHETIC')).toBeInTheDocument()
  })

  it('opens a breakdown with the first rows only, and ranks the top delays and overruns', async () => {
    const many = { ...metric('supplier_lead_time'), breakdown: Array.from({ length: 30 }, (_, i) => ({ dimension: 'item', key: `RM${i}`, receipts: i + 1, avg_days: 10 })) }
    const reply: ThreadMetrics = { ...METRICS, metrics: METRICS.metrics.map((m) => (m.key === many.key ? many : m)) }
    openApp('/insights?tab=metrics', { ...REPLIES, '/api/thread/metrics': { body: reply } })
    await waitFor(() => expect(card('supplier_lead_time')).not.toBeNull())

    const breakdown = card('supplier_lead_time').querySelector('[data-breakdown]') as HTMLElement
    expect(within(breakdown).getByText('Breakdown (30 rows)')).toBeInTheDocument()
    const table = within(breakdown).getByRole('table', { name: 'Supplier lead time breakdown' })
    expect(within(table).getAllByRole('row')).toHaveLength(1 + 8)
    expect(within(table).getByRole('columnheader', { name: 'Average days' })).toBeInTheDocument()
    fireEvent.click(within(breakdown).getByRole('button', { name: 'Show all 30' }))
    expect(within(table).getAllByRole('row')).toHaveLength(1 + 30)

    const delays = within(screen.getByRole('list', { name: 'Top delays by product' })).getAllByRole('listitem')
    expect(delays).toHaveLength(1)
    expect(delays[0]).toHaveTextContent('FG1 - Item FG1')
    expect(delays[0]).toHaveTextContent('6 h late in total')
    const ops = within(screen.getByRole('list', { name: 'Top cost overruns by operation' })).getAllByRole('listitem')
    expect(ops.map((li) => li.textContent?.slice(0, 1))).toEqual(['1', '2', '3', '4', '5'])
    expect(ops[0]).toHaveTextContent('Machined component: op 20 CNC turning')
    expect(ops[0]).toHaveTextContent('INR 300 over plan')
    expect(screen.getByRole('list', { name: 'Top delays by operation' })).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Top cost overruns by product' })).toHaveTextContent('INR 1,112 over plan')
  })

  it('keeps the product filter in the address', async () => {
    const fetch = openApp('/insights?tab=metrics')
    await waitFor(() => expect(card('shortages')).not.toBeNull())
    const form = within(screen.getByRole('form', { name: 'Metric filters' }))
    fireEvent.change(form.getByLabelText('Product'), { target: { value: 'fg1' } })
    fireEvent.click(form.getByRole('button', { name: 'Show' }))
    await waitFor(() => expect(where()).toBe('/insights?tab=metrics&product=FG1'))
    await waitFor(() => expect(gets(fetch)).toContain('/api/thread/metrics?product=FG1'))
  })

  it('says how to make the records when they are not generated, and offers Try again on a failure', async () => {
    openApp('/insights?tab=metrics', { ...REPLIES, '/api/thread/metrics': { body: METRICS_NOT_READY } })
    const box = await waitFor(() => {
      const found = document.querySelector('[data-demo-not-ready]') as HTMLElement
      expect(found).not.toBeNull()
      return found
    })
    expect(box).toHaveTextContent('The production records are not generated yet')
    expect(box.querySelector('[data-command]')).toHaveTextContent('python ml/production_demo.py')
    expect(box).toHaveTextContent('Missing tables: sim_items')
    expect(screen.getByRole('note', { name: 'Simulated / synthetic demo data' })).toBeInTheDocument()
  })

  it('shows a failure with Try again', async () => {
    let calls = 0
    openApp('/insights', {
      ...REPLIES,
      '/api/thread/metrics': () => (++calls === 1
        ? { status: 503, body: { detail: 'The production thread records (MySQL) can\'t be read right now.' } }
        : { body: METRICS }),
    })
    expect(await screen.findByRole('alert')).toHaveTextContent('can\'t be read right now')
    expect(screen.getByRole('note', { name: 'Simulated / synthetic demo data' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(card('shortages')).not.toBeNull())
  })
})

describe('Manufacturing insights: the cost', () => {
  it('shows planned against actual by element, with the calibration and the real freight beside it', async () => {
    openApp('/insights?tab=cost&product=FG1')
    const table = await screen.findByRole('table', { name: 'Planned and actual cost by element' })
    const rows = [...table.querySelectorAll('[data-element]')].map((r) => (r as HTMLElement).dataset.element)
    expect(rows).toEqual(COST_FG1.elements.map((e) => e.key))
    const machine = table.querySelector('[data-element="machine_time"]') as HTMLElement
    expect(machine).toHaveTextContent('Machine time (CNC)')
    expect(machine).toHaveTextContent('INR 500')
    expect(machine).toHaveTextContent('INR 766.67')
    expect(machine).toHaveTextContent('+53.3 %')
    expect(machine).toHaveTextContent('INR 383.33') // a unit
    expect(within(table.querySelector('[data-element="freight"]') as HTMLElement).getByText('REAL')).toBeInTheDocument()
    expect(document.querySelectorAll('[data-bars] [data-bar]')).toHaveLength(10) // the bars: production elements only

    // the totals
    expect(document.querySelector('[data-tile="Planned total"]')).toHaveTextContent('INR 3,368')
    expect(document.querySelector('[data-tile="Actual total"]')).toHaveTextContent('INR 4,480')
    expect(document.querySelector('[data-tile="Actual a unit with freight"]')).toHaveTextContent('INR 2,340')

    // the calibration: beside the split, simulated against calibrated - never inside the element table
    const beside = document.querySelector('[data-cost-beside]') as HTMLElement
    const calibration = beside.querySelector('[data-calibration]') as HTMLElement
    expect(calibration).toHaveTextContent('Simulated actual a unit')
    expect(calibration).toHaveTextContent('INR 2,240')
    expect(calibration).toHaveTextContent('Calibrated actual a unit')
    expect(calibration).toHaveTextContent('INR 1,120')
    expect(calibration).toHaveTextContent('Calibrated planned a unit')
    expect(calibration).toHaveTextContent('INR 842')
    expect(within(beside).getByText('CALIBRATED - ASSUMPTION')).toBeInTheDocument()
    expect(table).not.toHaveTextContent('INR 1,120')
    expect(table).not.toHaveTextContent('INR 842')

    // the freight: REAL, with its coverage
    const freight = beside.querySelector('[data-freight]') as HTMLElement
    expect(freight.querySelector('[data-coverage]')).toHaveTextContent('Coverage: 50 % of the pumps')
    expect(screen.getByRole('meter', { name: 'Freight coverage' })).toHaveAttribute('aria-valuenow', '50')
    expect(within(freight.closest('section') as HTMLElement).getByText('REAL')).toBeInTheDocument()

    // the cost version
    expect(document.querySelector('[data-cost-scope] [data-cost-version]')).toHaveTextContent(COST_FG1.cost_version!)

    // the three-way match: counts by status and the rows
    const match = document.querySelector('[data-three-way]') as HTMLElement
    expect(match.querySelector('[data-match-summary]')).toHaveTextContent('4 lots: 1 matched · 1 explained · 2 with a problem')
    expect([...match.querySelectorAll('[data-match-count]')].map((li) => li.textContent)).toEqual([
      'Matched 1', 'Matched, difference explained 1', 'No purchase order 1', 'No invoice yet 1',
    ])
    const lot = match.querySelector('[data-lot="LOT-RM1-001"]') as HTMLElement
    expect(lot).toHaveTextContent('Matched, difference explained')
    expect(lot).toHaveTextContent('1 piece lost at the vendor, not billed')
    expect(lot).toHaveTextContent('SINV-1, SINV-2')

    // the orders of the product open that order's cost
    expect(screen.getByRole('table', { name: 'Cost per order' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('table', { name: 'Cost per order' })).getByRole('link', { name: 'PO-1' }))
    await waitFor(() => expect(where()).toBe('/insights?tab=cost&order=PO-1'))
    expect(await screen.findByRole('table', { name: 'Order tree cost' })).toBeInTheDocument()
    const usage = document.querySelector('[data-material-usage]') as HTMLElement
    expect(usage.querySelector('[data-usage-summary]')).toHaveTextContent('3 orders, 5 lines: 0 over the requirement · 1 under')
    const lines = within(usage).getByRole('table', { name: 'Material usage per line' })
    expect(lines.querySelector('[data-usage="under"]')).toHaveTextContent('CTN (Carton)')
  })

  it('picks every product, a serial, or a product with the picker', async () => {
    const fetch = openApp('/insights?tab=cost')
    const products = await screen.findByRole('table', { name: 'Cost per product' })
    expect(products).toHaveTextContent('FG1')
    expect(document.querySelector('[data-three-way]')).toBeNull()
    expect(screen.getByText('Pick a product, an order or a pump to check the lots it used.')).toBeInTheDocument()
    expect(screen.getByText(COST_ALL.notes[0])).toBeInTheDocument()

    const form = within(screen.getByRole('form', { name: 'Cost of' }))
    fireEvent.change(form.getByLabelText('Cost of'), { target: { value: 'serial' } })
    fireEvent.change(form.getByLabelText('Code'), { target: { value: 'sn-1-001' } })
    fireEvent.click(form.getByRole('button', { name: 'Show' }))
    await waitFor(() => expect(where()).toBe('/insights?tab=cost&serial=SN-1-001'))
    expect(await screen.findByRole('table', { name: 'The pump\'s own lots' })).toHaveTextContent('LOT-MOT-001')
    expect(screen.getByRole('link', { name: 'Open on the Production page' })).toHaveAttribute('href', '/production?tab=serials&serial=SN-1-001')
    expect(gets(fetch)).toContain('/api/thread/cost?serial=SN-1-001')
  })
})

describe('Manufacturing insights: make or buy', () => {
  it('compares in house with a buy option that is clearly an assumption, with the reasons', async () => {
    openApp('/insights?tab=make-or-buy')
    const item = await waitFor(() => {
      const found = document.querySelector('[data-mob-item="MC1"]') as HTMLElement
      expect(found).not.toBeNull()
      return found
    })
    const banner = screen.getByRole('note', { name: 'The buy option is an assumption' })
    expect(banner).toHaveTextContent('Assumption - replace with a real quote')
    expect(banner).toHaveTextContent('0.9 - 1.4')
    const table = within(item).getByRole('table', { name: 'Make or buy MC1' })
    const buyHead = within(table).getAllByRole('columnheader')[2]
    expect(buyHead).toHaveTextContent('Buy from Synthetic Supplier 01')
    expect(within(buyHead).getByText('Assumption - replace with a real quote')).toBeInTheDocument()
    expect(within(table).getByRole('row', { name: /Cost a good piece/ })).toHaveTextContent('INR 850')
    expect(within(table).getByRole('row', { name: /Cost a good piece/ })).toHaveTextContent('INR 1,072')
    expect(within(table).getByRole('row', { name: /Lead time/ })).toHaveTextContent('27 days')
    expect(within(table).getByRole('row', { name: /Quality/ })).toHaveTextContent('33.3 % scrap')
    const rec = item.querySelector('[data-recommendation]') as HTMLElement
    expect(rec.querySelector('[data-decision]')).toHaveTextContent('Make - but CNC capacity is tight; get a real quote to free it')
    expect(within(rec).getAllByRole('listitem')).toHaveLength(MAKE_OR_BUY.items[0].recommendation.reasons.length)
    expect(within(rec).getByText('Assumption - replace with a real quote')).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'CNC work centres' })).toHaveTextContent('CNC-MC01')
  })

  it('opens one part from the address', async () => {
    const fetch = openApp('/insights?tab=make-or-buy&item=mc1')
    await waitFor(() => expect(document.querySelector('[data-mob-item="MC1"]')).not.toBeNull())
    expect(gets(fetch)).toContain('/api/thread/make-or-buy?item=MC1')
  })
})

describe('Manufacturing insights: the assumptions register', () => {
  it('lists the register with its counts and the Unverified note, and filters by area, module and text', async () => {
    const fetch = openApp('/insights?tab=assumptions')
    const table = await screen.findByRole('table', { name: 'Assumptions' })
    expect(within(table).getAllByRole('row')).toHaveLength(1 + 25) // the first 25 of 80
    expect(screen.getByRole('button', { name: 'Show all 80' })).toBeInTheDocument()
    expect(document.querySelector('[data-unverified-note]')).toHaveTextContent('Every assumption is Unverified until someone approves it.')
    expect(document.querySelector('[data-status-count="Unverified"]')).toHaveTextContent('Unverified: 80')
    expect(document.querySelector('[data-module-count="ml/bom_demo.py"]')).toHaveTextContent('ml/bom_demo.py: 38')
    expect(screen.getByText(/80 shown of 80 assumptions/)).toBeInTheDocument()

    const form = within(screen.getByRole('form', { name: 'Assumption filters' }))
    expect(within(form.getByLabelText('Status')).getAllByRole('option').map((o) => o.textContent))
      .toEqual(['All statuses', 'Unverified (80)', 'Under review (0)', 'Approved (0)', 'Rejected (0)', 'Superseded (0)'])

    // area: filtered by the server
    fireEvent.change(form.getByLabelText('Area'), { target: { value: 'Supply' } })
    await waitFor(() => expect(where()).toBe('/insights?tab=assumptions&area=Supply'))
    await waitFor(() => expect(screen.getByText(/6 shown of 80 assumptions/)).toBeInTheDocument())
    expect(gets(fetch)).toContain('/api/thread/assumptions?area=Supply')

    // text: filtered by the server; module: filtered here, on the rows the server sent
    window.history.pushState(null, '', '/insights?tab=assumptions')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await waitFor(() => expect(screen.getByText(/80 shown of 80 assumptions/)).toBeInTheDocument())
    const again = within(screen.getByRole('form', { name: 'Assumption filters' }))
    fireEvent.change(again.getByLabelText('Search'), { target: { value: 'scrap' } })
    fireEvent.click(again.getByRole('button', { name: 'Search' }))
    await waitFor(() => expect(screen.getByText(/10 shown of 80 assumptions/)).toBeInTheDocument())
    fireEvent.change(within(screen.getByRole('form', { name: 'Assumption filters' })).getByLabelText('Module'), { target: { value: 'ml/bom_demo.py' } })
    await waitFor(() => expect(where()).toBe('/insights?tab=assumptions&module=ml%2Fbom_demo.py&q=scrap'))
    await waitFor(() => expect(screen.getByText(/6 shown of 80 assumptions/)).toBeInTheDocument())
    const ids = [...document.querySelectorAll('[data-assumption]')].map((r) => (r as HTMLElement).dataset.assumption)
    expect(ids).toEqual(ASSUMPTIONS_SCRAP.assumptions.filter((a) => a.module === 'ml/bom_demo.py').map((a) => a.assumption_id))
    expect(gets(fetch).filter((u) => u.startsWith('/api/thread/assumptions?q=scrap'))).toHaveLength(1) // the module is not sent
  })

  it('says how to make the register when it is not made yet', async () => {
    openApp('/insights?tab=assumptions', { ...REPLIES, '/api/thread/assumptions': { body: ASSUMPTIONS_NOT_READY } })
    const box = await waitFor(() => {
      const found = document.querySelector('[data-demo-not-ready]') as HTMLElement
      expect(found).not.toBeNull()
      return found
    })
    expect(box).toHaveTextContent('The assumptions register is not made yet')
    expect(box.querySelector('[data-command]')).toHaveTextContent('python ml/assumptions_register.py')
  })
})
