// 16-Dec: the Order to sale page (/order-to-sale, every user), against replies in the REAL shape of
// /api/order-to-sale/... (test/orderToSaleReplies.ts, made by portal/order_to_sale.py from the backend test's fixture):
// the menu item (under Intelligence, after Supply), the real-vs-simulated banner, the KPIs (revenue REAL, margin
// calibrated - an assumption), the 14-step handoff chain with its gate states (ok / failed / not checked), the
// orders list with its filters in the address, one order end to end (timeline with REAL / SIMULATED steps, the links
// to Production and Supply, the margin), the candidates of an SO with two lines, the example order, the maintenance
// work orders, the capacity plan (bars, over capacity) and the not-generated / failed states. fetch is a fake.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'
import type { OtsOverview } from '../orderToSaleTypes'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import {
  BLOCKED, CANDIDATES, CAPACITY, CAPACITY_MAY, EXAMPLE, MAINTENANCE, MAINTENANCE_MC01, NOT_READY, ORDER, ORDERS, OVERVIEW,
  REAL_NOTE, SIM_NOTE,
} from '../test/orderToSaleReplies'
import { ASHA } from '../test/render'
import { EXAMPLE_PATH, fyText, gateState, orderLinePath, otsPath, otsTabOf, supplyLotPath, supplyOspPath } from './orderToSaleData'
import { barMonth } from './OrderToSaleOps'

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/order-to-sale': { body: OVERVIEW },
  '/api/order-to-sale/orders': { body: ORDERS },
  '/api/order-to-sale/orders?product=FG00849': { body: ORDERS },
  '/api/order-to-sale/orders?status=late': { body: ORDERS },
  '/api/order-to-sale/order?line=11': { body: ORDER },
  '/api/order-to-sale/order?line=15': { body: BLOCKED },
  '/api/order-to-sale/order?so=1': { body: CANDIDATES },
  '/api/order-to-sale/example': { body: EXAMPLE },
  '/api/order-to-sale/maintenance': { body: MAINTENANCE },
  '/api/order-to-sale/maintenance?machine=MC01': { body: MAINTENANCE_MC01 },
  '/api/order-to-sale/capacity': { body: CAPACITY },
  '/api/order-to-sale/capacity?month=2024-05': { body: CAPACITY_MAY },
}

const where = () => window.location.pathname + window.location.search
const tile = (label: string) => document.querySelector(`[data-tile="${label}"]`) as HTMLElement
const gets = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.filter(([, init]) => (init?.method ?? 'GET') === 'GET').map(([u]) => u)

function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

describe('Order to sale: the helpers', () => {
  it('writes the address, the tab, the gate state and the links', () => {
    expect(otsPath()).toBe('/order-to-sale')
    expect(otsPath({ tab: 'overview' })).toBe('/order-to-sale')
    expect(otsPath({ tab: 'orders', product: 'FG00849', status: 'late', q: ' ' })).toBe('/order-to-sale?tab=orders&product=FG00849&status=late')
    expect(orderLinePath(11)).toBe('/order-to-sale?tab=orders&line=11')
    expect(EXAMPLE_PATH).toBe('/order-to-sale?tab=orders&example=1')
    expect(otsPath({ tab: 'capacity', month: '2024-05', work_centre: 'ASSY-FIN' })).toBe('/order-to-sale?tab=capacity&month=2024-05&work_centre=ASSY-FIN')
    expect(otsTabOf('Capacity')).toBe('capacity')
    expect(otsTabOf('nothing')).toBe('overview')
    expect([gateState(true), gateState(false), gateState(null)]).toEqual(['ok', 'failed', 'not_checked'])
    expect(fyText('2425')).toBe('2024-25')
    expect(supplyLotPath('LOT-PP-MOT-0750-001')).toBe('/supply?lot=LOT-PP-MOT-0750-001')
    expect(supplyOspPath('OSP-00001')).toBe('/supply?osp=OSP-00001')
    expect(barMonth(CAPACITY, '')).toBe('2024-05') // no month picked: the month of the highest load
    expect(barMonth(CAPACITY, '2024-04')).toBe('2024-04')
  })
})

describe('Order to sale: the overview', () => {
  it('is in the menu after Supply and shows the real-vs-simulated banner, the KPIs and the chain', async () => {
    const fetch = openApp('/order-to-sale')
    await waitFor(() => expect(document.querySelectorAll('[data-step]')).toHaveLength(14))

    const menu = within(screen.getByRole('navigation', { name: 'Main menu' }))
    const intelligence = within(menu.getByRole('group', { name: 'Intelligence' })).getAllByRole('link').map((a) => a.textContent)
    expect(intelligence.indexOf('Order to sale')).toBe(intelligence.indexOf('Supply') + 1)
    expect(menu.getByRole('link', { name: 'Order to sale' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('heading', { level: 1, name: 'Order to sale' })).toBeInTheDocument()
    expect(document.title).toBe('Order to sale · SS Manufacturing')
    expect(gets(fetch)).toContain('/api/order-to-sale')

    // the banner: the real note and the simulated note, each with its mark
    const banner = screen.getByRole('note', { name: 'Real and simulated data' })
    expect(banner).toHaveTextContent(REAL_NOTE)
    expect(banner).toHaveTextContent(SIM_NOTE)
    expect(within(banner).getByText('REAL DATA')).toBeInTheDocument()
    expect(within(banner).getByText('SIMULATED')).toBeInTheDocument()

    // the KPIs
    expect(tile('Orders')).toHaveTextContent('7')
    expect(tile('Orders')).toHaveTextContent('6 sales orders · 4 customers · 2 pumps')
    expect(tile('Units invoiced')).toHaveTextContent('9')
    expect(tile('Units invoiced')).toHaveTextContent('6 with a serial · 3 from older stock (no serial)')
    expect(tile('On time')).toHaveTextContent('50 %')
    expect(tile('On time')).toHaveTextContent('2 of 4 delivered shipments')
    expect(tile('Revenue (real)')).toHaveTextContent('INR 1,98,000')
    expect(tile('Calibrated cost')).toHaveTextContent('INR 88,200')
    expect(tile('Margin (calibrated - assumption)')).toHaveTextContent('INR 37,800 · 30 %')
    expect(tile('Margin (calibrated - assumption)')).toHaveTextContent('not a business number')
    expect(tile('Returns')).toHaveTextContent('4')
    expect(tile('Maintenance downtime')).toHaveTextContent('1 h 40 min')
    expect(tile('Capacity: highest load')).toHaveTextContent('216.7 %')
    expect(tile('Capacity: highest load')).toHaveTextContent('TEST-RUN in 2024-05 · 1 of 6 work-centre months over capacity')

    // the chain: 14 steps in order, step 3 (capacity) failed, the rest ok
    const chain = screen.getByRole('list', { name: 'Handoff chain' })
    const items = [...chain.querySelectorAll(':scope > li')] as HTMLElement[]
    expect(items.map((li) => li.dataset.step)).toEqual(Array.from({ length: 14 }, (_, i) => String(i + 1)))
    expect(items.map((li) => li.dataset.gate)).toEqual(['ok', 'ok', 'failed', ...Array(11).fill('ok')])
    expect(within(items[2]).getByText('Gate failed')).toBeInTheDocument()
    expect(items[2]).toHaveTextContent('1 of 6 work-centre months over capacity; highest TEST-RUN 2024-05 216.7 %.')
    expect(items[0]).toHaveTextContent('Sales / customer team')
    expect(items[0]).toHaveTextContent('Product engineering')
    expect(items[0]).toHaveTextContent('A customer order line for a pump is booked (real sales order line).')
    expect(within(items[0]).getByRole('list', { name: 'Records out' })).toHaveTextContent('sim_order_configurations')
    expect(items[0]).toHaveTextContent('Real-data gap: Real: order line, order date, promised date')
    expect(within(items[13]).getByText('Support loop')).toBeInTheDocument()
    // the data basis: step 2 simulated only, step 1 real + simulated
    expect(within(items[1]).queryByText('REAL DATA')).toBeNull()
    expect(within(items[1]).getByText('SIMULATED')).toBeInTheDocument()
    expect(within(items[0]).getByText('REAL DATA')).toBeInTheDocument()

    // the roles, the calibration (factor spread) and the notes
    expect(within(screen.getByRole('list', { name: 'Roles' })).getAllByRole('listitem')).toHaveLength(12)
    expect(tile('Lowest factor')).toHaveTextContent('0.933')
    expect(tile('Lowest factor')).toHaveTextContent('FG01241')
    expect(tile('Highest factor')).toHaveTextContent('1')
    expect(screen.getAllByText('CALIBRATED - ASSUMPTION').length).toBeGreaterThan(0)
    const notes = screen.getByRole('list', { name: 'Notes on the data' })
    expect([...notes.querySelectorAll('[data-note]')].map((n) => (n as HTMLElement).dataset.note)).toEqual(['real', 'simulated', 'calibrated', 'gap', 'delivery'])
    expect(document.querySelector('[data-real-checks]')).toHaveTextContent('5 of 5 invoice lines belong to a sales order line')
  })

  it('says "Not checked" for a gate the server could not check', async () => {
    const overview: OtsOverview = {
      ...OVERVIEW, chain: OVERVIEW.chain.map((s) => (s.step_no === 5 ? { ...s, live: { ...s.live, ok: null } } : s)),
    }
    openApp('/order-to-sale', { ...REPLIES, '/api/order-to-sale': { body: overview } })
    await waitFor(() => expect(document.querySelectorAll('[data-step]')).toHaveLength(14))
    const five = document.querySelector('[data-step="5"]') as HTMLElement
    expect(five.dataset.gate).toBe('not_checked')
    expect(within(five).getByText('Not checked')).toBeInTheDocument()
  })

  it('says how to make the records when they are not generated yet', async () => {
    openApp('/order-to-sale', { ...REPLIES, '/api/order-to-sale': { body: NOT_READY } })
    expect(await screen.findByText('The order-to-sale records are not generated yet')).toBeInTheDocument()
    expect(document.querySelector('[data-command]')).toHaveTextContent('python ml/order_to_sale_demo.py')
    expect(screen.getByText(/Missing tables: sim_roles, sim_process_handoffs/)).toBeInTheDocument()
    expect(document.querySelector('[data-step]')).toBeNull()
  })

  it('shows the server\'s message and reads again on Try again', async () => {
    let calls = 0
    const fetch = openApp('/order-to-sale', {
      ...REPLIES,
      '/api/order-to-sale': () => (calls++ === 0
        ? { status: 503, body: { detail: 'The database cannot be read right now.', error: 'The database cannot be read right now.' } }
        : { body: OVERVIEW }),
    })
    expect(await screen.findByRole('alert')).toHaveTextContent('The database cannot be read right now.')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(document.querySelectorAll('[data-step]')).toHaveLength(14))
    expect(gets(fetch).filter((u) => u === '/api/order-to-sale')).toHaveLength(2)
  })
})

describe('Order to sale: the orders', () => {
  it('lists the real order lines; the filters go into the address and the request', async () => {
    const fetch = openApp('/order-to-sale?tab=orders')
    const table = await screen.findByRole('table', { name: 'Customer order lines' })
    expect(within(table).getAllByRole('row')).toHaveLength(8) // the head + 7 lines
    expect(screen.getByRole('link', { name: 'Orders' })).toHaveAttribute('aria-current', 'page')
    expect(tile('Revenue (real)')).toHaveTextContent('INR 1,98,000')
    expect(tile('On time')).toHaveTextContent('1 of 3 delivered lines')
    const blocked = document.querySelector('[data-order-line="15"]') as HTMLElement
    expect(within(blocked).getByText('Blocked')).toBeInTheDocument()
    expect(document.querySelector('[data-order-line="12"] [data-delivery]')).toHaveTextContent('Late')
    expect(document.querySelector('[data-order-line="11"] [data-delivery]')).toHaveTextContent('On time')
    expect(document.querySelector('[data-order-line="16"] [data-delivery]')).toHaveTextContent('In transit')

    fireEvent.change(screen.getByLabelText('Product'), { target: { value: 'FG00849' } })
    await waitFor(() => expect(where()).toBe('/order-to-sale?tab=orders&product=FG00849'))
    await waitFor(() => expect(gets(fetch)).toContain('/api/order-to-sale/orders?product=FG00849'))
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => expect(where()).toBe('/order-to-sale?tab=orders'))

    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'late' } })
    await waitFor(() => expect(gets(fetch)).toContain('/api/order-to-sale/orders?status=late'))

    // a line opens that order
    fireEvent.click(await screen.findByRole('link', { name: 'Open SO 1 line 11' }))
    await waitFor(() => expect(where()).toBe('/order-to-sale?tab=orders&line=11'))
    expect(await screen.findByRole('heading', { name: 'SO 1 line 11' })).toBeInTheDocument()
  })

  it('shows one order end to end: the timeline, the cards and the links into Production and Supply', async () => {
    const fetch = openApp('/order-to-sale?tab=orders&line=11')
    const timeline = await screen.findByRole('list', { name: 'Order timeline' })
    expect(gets(fetch)).toContain('/api/order-to-sale/order?line=11')
    const steps = [...timeline.querySelectorAll('[data-timeline-step]')] as HTMLElement[]
    expect(steps).toHaveLength(14)
    expect(steps.every((s) => s.dataset.gate === 'ok')).toBe(true)
    // REAL vs SIMULATED: step 1 (the real order line) and 12 (the real invoice) are real, 2 and 11 simulated
    expect(steps.map((s) => s.dataset.real)).toEqual(['yes', 'no', 'no', 'no', 'no', 'yes', 'no', 'no', 'yes', 'yes', 'no', 'yes', 'yes', 'no'])
    expect(within(steps[0]).getByText('REAL DATA')).toBeInTheDocument()
    expect(within(steps[1]).getByText('SIMULATED')).toBeInTheDocument()
    expect(steps[0]).toHaveTextContent('Product engineering')
    expect(steps[0]).toHaveTextContent('02-Apr-2024')
    expect(within(steps[10]).getByRole('list', { name: 'Records of step 11' })).toHaveTextContent('POD-00001')

    // the header (the real order line) and the customer from the API
    const header = document.querySelector('[data-ots-order="11"]') as HTMLElement
    expect(header).toHaveTextContent('Synthetic Customer 101 (C0101)')
    expect(header).toHaveTextContent('FY 2024-25')
    // configuration + BOM revisions used / not used
    expect(document.querySelector('[data-revision="MBOM-FG00849-A"][data-used="yes"]')).not.toBeNull()
    expect(document.querySelector('[data-revision="MBOM-FG00849-C"][data-used="no"]')).toHaveTextContent('Not used')
    // the pumps open on the Production page
    const pumps = screen.getByRole('table', { name: 'Pumps of this order' })
    expect(within(pumps).getByRole('link', { name: 'SN-TP-0001-001' })).toHaveAttribute('href', '/production?tab=serials&serial=SN-TP-0001-001')
    // the made casing is featured; its raw lot's outside processing opens on the Supply page
    const featured = document.querySelector('[data-made-part="PO-TP-0001-CS"]') as HTMLElement
    expect(featured.dataset.featured).toBe('yes')
    expect(within(featured).getByText('Featured')).toBeInTheDocument()
    expect(within(featured).getByRole('link', { name: 'OSP-00001' })).toHaveAttribute('href', '/supply?osp=OSP-00001')
    // the bought motor's supply chain
    const motor = document.querySelector('[data-bought-lot="LOT-PP-MOT-0750-001"]') as HTMLElement
    expect(within(motor).getByRole('link', { name: 'LOT-PP-MOT-0750-001' })).toHaveAttribute('href', '/supply?lot=LOT-PP-MOT-0750-001')
    expect(motor).toHaveTextContent('PO-SUP-00001')
    expect(motor).toHaveTextContent('GRN-00001')
    expect(motor).toHaveTextContent('IQC-00001 Accepted')
    expect(motor).toHaveTextContent('SINV-00001')
    // shipment: packing list, proof of delivery, on time against the real promised date
    const shipment = document.querySelector('[data-shipment="SHP-00002"]') as HTMLElement
    expect(shipment).toHaveTextContent('PKL-00002')
    expect(shipment).toHaveTextContent('POD-00002')
    expect(within(shipment).getByText('On time')).toBeInTheDocument()
    // the invoice lines are real
    const invoices = screen.getByRole('table', { name: 'Invoice lines' })
    expect(within(invoices).getAllByRole('row')).toHaveLength(3)
    expect(invoices.querySelectorAll('[data-real="yes"]')).toHaveLength(2)
    // the credit note (real) and the return (simulated handling)
    expect(within(screen.getByRole('table', { name: 'Credit notes' })).getByText('CN/1')).toBeInTheDocument()
    expect(document.querySelector('[data-return="RET-00001"]')).toHaveTextContent('Commercial return')
    // the margin math: real revenue, simulated cost, factor, calibrated cost
    const margin = screen.getByLabelText('Margin math')
    expect(margin).toHaveTextContent('RevenueREAL DATAINR 90,000')
    expect(margin).toHaveTextContent('Simulated costSIMULATEDINR 42,000')
    expect(margin).toHaveTextContent('Calibration factor1')
    expect(margin).toHaveTextContent('Margin (calibrated)INR 18,000 · 30 %')
    expect(document.querySelector('[data-margin-math]')).toHaveTextContent('simulated cost 42,000.00 INR x factor 1')
    // capacity and maintenance of this order
    expect(within(screen.getByRole('table', { name: 'Capacity of this order' })).getAllByRole('row')).toHaveLength(3)
    expect(within(screen.getByRole('table', { name: 'Maintenance of this order' })).getByText('MWO-00001')).toBeInTheDocument()
  })

  it('shows a failed gate on a blocked order', async () => {
    openApp('/order-to-sale?tab=orders&line=15')
    const timeline = await screen.findByRole('list', { name: 'Order timeline' })
    const steps = [...timeline.querySelectorAll('[data-timeline-step]')] as HTMLElement[]
    expect(steps.slice(0, 3).map((s) => s.dataset.gate)).toEqual(['failed', 'failed', 'not_checked'])
    expect(within(steps[0]).getByText('Gate failed')).toBeInTheDocument()
    expect(document.querySelector('[data-production-panel="invoices"]')).toHaveTextContent('Not invoiced yet.')
  })

  it('asks which line when an SO number names two pump lines', async () => {
    openApp('/order-to-sale?tab=orders&so=1')
    const choose = await screen.findByRole('list', { name: 'Order lines to choose from' })
    const links = within(choose).getAllByRole('link')
    expect(links.map((a) => a.textContent)).toEqual(['SO 1 line 18', 'SO 1 line 11'])
    expect(screen.getByRole('heading', { name: 'This request names 2 pump order lines - choose one' })).toBeInTheDocument()
    fireEvent.click(links[1])
    await waitFor(() => expect(where()).toBe('/order-to-sale?tab=orders&line=11'))
    expect(await screen.findByRole('list', { name: 'Order timeline' })).toBeInTheDocument()
  })

  it('opens the example order from the button', async () => {
    const fetch = openApp('/order-to-sale?tab=orders')
    await screen.findByRole('table', { name: 'Customer order lines' })
    fireEvent.click(screen.getByRole('button', { name: 'Example order' }))
    await waitFor(() => expect(where()).toBe('/order-to-sale?tab=orders&example=1'))
    expect(await screen.findByText(/The first delivered invoice line of FG00849/)).toBeInTheDocument()
    expect(gets(fetch)).toContain('/api/order-to-sale/example')
    expect(screen.getByRole('heading', { name: 'SO 1 line 11' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /All orders/ })).toHaveAttribute('href', '/order-to-sale?tab=orders')
  })
})

describe('Order to sale: maintenance and capacity', () => {
  it('lists the maintenance work orders; the machine filter goes into the address', async () => {
    const fetch = openApp('/order-to-sale?tab=maintenance')
    const table = await screen.findByRole('table', { name: 'Maintenance work orders' })
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(tile('Downtime')).toHaveTextContent('1 h 40 min')
    expect(tile('Spare parts')).toHaveTextContent('INR 4,850')
    expect(document.querySelector('[data-work-order="MWO-00001"]')).toHaveTextContent('On a production route')
    expect(document.querySelector('[data-work-order="MWO-00002"]')).toHaveTextContent('Not on a route')
    fireEvent.change(screen.getByLabelText('Machine'), { target: { value: 'MC01' } })
    await waitFor(() => expect(where()).toBe('/order-to-sale?tab=maintenance&machine=MC01'))
    await waitFor(() => expect(gets(fetch)).toContain('/api/order-to-sale/maintenance?machine=MC01'))
    await waitFor(() => expect(within(screen.getByRole('table', { name: 'Maintenance work orders' })).getAllByRole('row')).toHaveLength(2))
  })

  it('draws a utilisation bar per work centre and flags the one over capacity; the month picker reads that month', async () => {
    const fetch = openApp('/order-to-sale?tab=capacity')
    const bars = await screen.findByRole('list', { name: 'Utilisation in 2024-05' })
    const rows = [...bars.querySelectorAll('[data-work-centre]')] as HTMLElement[]
    const over = rows.filter((r) => r.dataset.over === 'yes').map((r) => r.dataset.workCentre)
    expect(over).toEqual(['TEST-RUN'])
    const test = rows.find((r) => r.dataset.workCentre === 'TEST-RUN')!
    expect(within(test).getByText('Over capacity')).toBeInTheDocument()
    expect(within(test).getByRole('meter')).toHaveAttribute('aria-valuenow', '100')
    expect(within(test).getByRole('meter')).toHaveAccessibleName(/TEST-RUN: 216.7 % planned.*over capacity/)
    expect(screen.getByText(/No month picked: showing 2024-05/)).toBeInTheDocument()
    expect(tile('Over capacity')).toHaveTextContent('1')
    expect(document.querySelector('[data-month="2024-05"]')).toHaveTextContent('TEST-RUN')

    fireEvent.change(screen.getByLabelText('Month'), { target: { value: '2024-05' } })
    await waitFor(() => expect(where()).toBe('/order-to-sale?tab=capacity&month=2024-05'))
    await waitFor(() => expect(gets(fetch)).toContain('/api/order-to-sale/capacity?month=2024-05'))
    await waitFor(() => expect(screen.queryByText(/No month picked/)).toBeNull())
  })
})
