// 22-Dec: the customer ML popups of the Product Lifecycle page (LifecycleCustomerMl.tsx): the launcher under a stage's
// ML blocks (and the segment chips), the popup's KPI tiles + charts with their badges, the drills (down: a bar /
// bubble / matrix row / arrow / list row; up: a crumb and Back; across: another segment / rule and the same customer
// in the other popups; through: allowed pages only), keys stay inside, the error + retry, no demo words; the option
// builders (customerMlOption.ts).
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { readColours } from '../charts/chartOption'
import { customerMlChartLabel, customerMlClickable, customerMlOption, customerMlTarget } from '../charts/customerMlOption'
import type { CustomerMlChart } from '../customerMlTypes'
import type { LifecycleMl } from '../lifecycleTypes'
import {
  BASKET_OVERVIEW, BASKET_RULE, BUYERS_CUSTOMER, SEG_BIG, SEG_CUSTOMER, SEG_OVERVIEW,
} from '../test/customerMlReplies'
import { type FakeChart, charts } from '../test/fakeEcharts'
import { fakeFetch } from '../test/fakeFetch'
import { renderAt } from '../test/render'
import { CustomerMlLaunch, CustomerMlPopup } from './LifecycleCustomerMl'
import { EMPTY_SCOPE } from './lifecycleData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))
vi.mock('../charts/echartsLifecycle', () => ({}))

afterEach(() => {
  charts.length = 0
})

const SEG = '/api/lifecycle/v2/ml/segments'
const BIG = `${SEG}?segment=Big+regular+buyers`
const C14 = `${SEG}?segment=Big+regular+buyers&customer=C0014`
const BUYERS_C14 = '/api/lifecycle/v2/ml/buyers?customer=C0014'
const BASKET = '/api/lifecycle/v2/ml/basket'
const RULE = `${BASKET}?rule=FG00849%7EFG00500`
const BANNED = /\b(demo|synthetic|simulated)\b/i

function ml(key: string, values: LifecycleMl['values'] = []): LifecycleMl {
  return { key, title: key, kind: 'pattern', supervised: false, basis: 'predicted', input_basis: 'real', run_at: null, data_to: null,
    horizon: null, trained_on: null, validation: null, headline: '', values, caution: '', missing: null, record_ids: [] } as LifecycleMl
}

/** The fake chart drawn inside one chart card. */
function chartIn(key: string): FakeChart {
  const found = charts.filter((c) => !c.disposed && c.dom.closest(`[data-customer-ml-chart="${key}"]`))
  expect(found.length).toBeGreaterThan(0)
  return found[found.length - 1]
}
function click(chart: FakeChart, params: unknown) {
  const handler = chart.on.mock.calls.find(([name]) => name === 'click')![1] as (p: unknown) => void
  act(() => handler(params))
}
const dialog = () => document.querySelector('[data-customer-ml]') as HTMLElement

describe('Customer ML popups: the launcher', () => {
  it('shows one button per ML block it can open and a chip per segment', async () => {
    fakeFetch({ [BIG]: { body: SEG_BIG } })
    renderAt('/lifecycle', <CustomerMlLaunch scope={EMPTY_SCOPE}
      ml={[ml('segments', [{ key: 'segment_0', label: 'Big regular buyers', value: 2, unit: 'count', basis: 'predicted', text: '2', sub: null, target: null, missing: null }]), ml('cross_sell')]} />)
    expect(document.querySelector('[data-open-customer-ml="segments"]')).not.toBeNull()
    expect(document.querySelector('[data-open-customer-ml="basket"]')).not.toBeNull()
    expect(document.querySelector('[data-open-customer-ml="buyers"]')).toBeNull()
    fireEvent.click(document.querySelector('[data-open-segment="Big regular buyers"]')!)
    expect(await screen.findByText("Top customers in 'Big regular buyers' by sales")).toBeTruthy()
    expect(dialog().getAttribute('data-customer-ml')).toBe('segments')
  })

  it('draws nothing for a stage without a customer model', () => {
    renderAt('/lifecycle', <CustomerMlLaunch scope={EMPTY_SCOPE} ml={[ml('machine_health')]} />)
    expect(document.querySelector('[data-customer-ml-launch]')).toBeNull()
  })
})

describe('Customer ML popups: segments', () => {
  it('shows KPI tiles and charts with badges, drills down by a bar and a row, up by a crumb and Back', async () => {
    const fetch = fakeFetch({ [SEG]: { body: SEG_OVERVIEW }, [BIG]: { body: SEG_BIG }, [C14]: { body: SEG_CUSTOMER } })
    const onClose = vi.fn()
    renderAt('/lifecycle', <CustomerMlPopup model="segments" scope={EMPTY_SCOPE} onClose={onClose} />)
    await screen.findByText('Customers segmented')
    const tiles = within(screen.getByRole('group', { name: 'Key figures' }))
    expect(tiles.getAllByText(/Predicted|Real/).length).toBeGreaterThanOrEqual(2)
    const share = document.querySelector('[data-chart-card="share"]') as HTMLElement
    expect(within(share).getAllByText('Predicted').length).toBeGreaterThan(0)
    expect(within(share).getByText('Real')).toBeTruthy()          // the sales series' badge
    await waitFor(() => expect(chartIn('share').types()).toEqual(['bar', 'bar']))
    expect(chartIn('profile').types()).toEqual(['scatter', 'scatter', 'scatter'])
    // drill down: a click on the first bar
    click(chartIn('share'), { dataIndex: 0 })
    await screen.findByText("Top customers in 'Big regular buyers' by sales")
    expect(fetch.mock.calls.map(([u]) => u)).toContain(BIG)
    // drill across: the current segment is marked
    expect(document.querySelector('[data-across="Big regular buyers"]')!.getAttribute('aria-current')).toBe('true')
    // drill down: a customer row
    fireEvent.click(document.querySelector('[data-item="C0014"]')!)
    await screen.findByText('Sales per sales month and the ML forecast')
    expect(screen.getByText('Lifetime sales')).toBeTruthy()
    expect(screen.getAllByText('No verified data').length).toBeGreaterThan(0)   // a missing value never reads 0
    // drill through: the Knowledge graph only
    expect(document.querySelector('[data-through="graph"]')!.getAttribute('href')).toBe('/graph?step=customer%3A14')
    // drill up: the segment crumb, then Back
    fireEvent.click(within(document.querySelector('[data-customer-ml-crumbs]') as HTMLElement).getByText('Big regular buyers'))
    await screen.findByText("Customers in 'Big regular buyers' (biggest first) · 2 of 2")
    fireEvent.click(document.querySelector('[data-customer-ml-back]')!)
    await screen.findByText('Sales per sales month and the ML forecast')
    expect(BANNED.test(dialog().textContent ?? '')).toBe(false)
  })

  it('keeps only allowed drill-through pages and keeps the keys inside the dialog', async () => {
    fakeFetch({ [SEG]: { body: SEG_OVERVIEW } })
    const outer = vi.fn()
    renderAt('/lifecycle', <div onKeyDown={outer}><CustomerMlPopup model="segments" scope={EMPTY_SCOPE} onClose={() => {}} /></div>)
    await screen.findByText('Customers segmented')
    const links = [...document.querySelectorAll('[data-customer-ml-through] a')].map((a) => a.getAttribute('href'))
    expect(links).toEqual(['/new?q=Which+segments'])                // the removed /production page is dropped
    fireEvent.keyDown(dialog().querySelector('[data-customer-ml-body]')!, { key: 'ArrowRight' })
    expect(outer).not.toHaveBeenCalled()
  })

  it('shows the error with Try again', async () => {
    let calls = 0
    fakeFetch({ [SEG]: () => (++calls === 1 ? { status: 503, body: { error: 'MySQL is down' } } : { body: SEG_OVERVIEW }) })
    renderAt('/lifecycle', <CustomerMlPopup model="segments" scope={EMPTY_SCOPE} onClose={() => {}} />)
    const alert = await screen.findByRole('alert')
    fireEvent.click(within(alert).getByText('Try again'))
    await screen.findByText('Customers segmented')
  })
})

describe('Customer ML popups: future buyers and market basket', () => {
  it('switches to the same customer in another popup (drill across) and drills from the matrix', async () => {
    const fetch = fakeFetch({ [C14]: { body: SEG_CUSTOMER }, [BUYERS_C14]: { body: BUYERS_CUSTOMER },
      '/api/lifecycle/v2/ml/buyers?item=FG00849': { body: { ...BUYERS_CUSTOMER, view: { ...BUYERS_CUSTOMER.view!, level: 'item', title: 'FG00849' } } } })
    renderAt('/lifecycle', <CustomerMlPopup model="segments" start={{ segment: 'Big regular buyers', customer: 'C0014' }} scope={EMPTY_SCOPE} onClose={() => {}} />)
    await screen.findByText('Sales per sales month and the ML forecast')
    fireEvent.click(document.querySelector('[data-customer-ml-tab="buyers"]')!)
    await screen.findByText('Products due, next 3 months')
    expect(fetch.mock.calls.map(([u]) => u)).toContain(BUYERS_C14)
    // 22-Dec: the notes only with "Show details" (the KPI tiles and charts first)
    expect(screen.queryByText(/No purchase probability is claimed/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Show details' }))
    expect(screen.getByText(/No purchase probability is claimed/)).toBeTruthy()
    await waitFor(() => expect(chartIn('matrix').types()).toEqual(['heatmap']))
    fireEvent.click(document.querySelector('[data-item="C0014~FG00849"]')!)
    await waitFor(() => expect(fetch.mock.calls.map(([u]) => u)).toContain('/api/lifecycle/v2/ml/buyers?item=FG00849'))
  })

  it('opens a rule from the network arrow and shows a missing note instead of an empty card', async () => {
    fakeFetch({ [BASKET]: { body: BASKET_OVERVIEW }, [RULE]: { body: BASKET_RULE } })
    renderAt('/lifecycle', <CustomerMlPopup model="basket" scope={EMPTY_SCOPE} onClose={() => {}} />)
    await screen.findByText('Rules shown')
    expect(screen.getByText('weak evidence')).toBeTruthy()
    expect(screen.getAllByText('Estimated').length).toBeGreaterThan(0)
    await waitFor(() => expect(chartIn('network').types()).toEqual(['graph']))
    click(chartIn('network'), { dataType: 'edge', dataIndex: 0 })
    await screen.findByText('Customers to offer')
    expect(screen.getAllByText(/Every customer of FG00849 already bought FG00500/).length).toBeGreaterThan(0)
    expect(document.querySelector('[data-customer-ml-empty]')!.textContent).toMatch(/^Data unavailable - /)
  })
})

describe('Customer ML popups: the option builders', () => {
  const colours = readColours('light')
  const heat = BUYERS_CUSTOMER.charts[0]
  const net = BASKET_OVERVIEW.charts[0]
  const scatter = SEG_OVERVIEW.charts[1]
  const bars = SEG_OVERVIEW.charts[0]

  it('maps a click to the drill values', () => {
    expect(customerMlTarget(bars, { dataIndex: 1 })).toEqual({ segment: 'Regular buyers' })
    expect(customerMlTarget(scatter, { data: { index: 2 } })).toEqual({ segment: 'Lapsed' })
    expect(customerMlTarget(heat, { data: [1, 0, 2] })).toEqual({ customer: 'C0014' })
    expect(customerMlTarget(net, { dataType: 'node', dataIndex: 0 })).toBeNull()
    expect(customerMlTarget(net, { dataType: 'edge', dataIndex: 0 })).toEqual({ rule: 'FG00849~FG00500' })
    expect([bars, scatter, heat, net].every(customerMlClickable)).toBe(true)
  })

  it('draws the forecast dashed, a heatmap with its scale and a network of arrows', () => {
    const trend = SEG_CUSTOMER.charts[0]
    const t = customerMlOption(trend, colours) as { series: { lineStyle: { type: string } }[] }
    expect(t.series.map((s) => s.lineStyle.type)).toEqual(['solid', 'dashed'])
    const h = customerMlOption(heat, colours) as { visualMap: { max: number }; series: { type: string }[] }
    expect(h.series[0].type).toBe('heatmap')
    expect(h.visualMap.max).toBe(2)
    const n = customerMlOption(net, colours) as { series: { type: string; edgeSymbol: string[]; links: unknown[] }[] }
    expect(n.series[0].type).toBe('graph')
    expect(n.series[0].edgeSymbol).toEqual(['none', 'arrow'])
    expect(n.series[0].links).toHaveLength(1)
    expect(customerMlChartLabel(net)).toMatch(/FG00849 to FG00500 lift 12.5/)
    const empty: CustomerMlChart = { ...heat, cells: [] } as CustomerMlChart
    expect(customerMlChartLabel(empty)).toMatch(/no values/)
  })
})
