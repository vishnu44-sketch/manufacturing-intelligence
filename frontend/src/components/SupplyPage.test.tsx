// 15-Dec: the Supply page (/supply) against replies in the REAL shape of /api/supply, /orders, /lot and /examples
// (test/supplyReplies.ts, made by portal/supply.py from the backend test's fixture): the menu entry, the synthetic
// notice with the reply's note, one card per supply path, vendor-held stock (open orders, overdue marked), the
// reconciliation checks, the invoices' three-way-match differences, the orders list with its filters in the address,
// the examples, one lot's chain (steps with owner and location after each, current state, checks), an open
// outside-processing order, and the not-generated / unknown lot states. fetch is a fake (no server).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { ASHA } from '../test/render'
import {
  SUPPLY_EXAMPLES, SUPPLY_LOT, SUPPLY_LOT_NOT_READY, SUPPLY_NOT_READY, SUPPLY_ORDERS, SUPPLY_ORDERS_OSP_OPEN, SUPPLY_OSP_OPEN,
  SUPPLY_OVERVIEW,
} from '../test/supplyReplies'

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/supply': { body: SUPPLY_OVERVIEW },
  '/api/supply/orders': { body: SUPPLY_ORDERS },
  '/api/supply/orders?path=buy': { body: SUPPLY_ORDERS },
  '/api/supply/orders?path=outside_process': { body: SUPPLY_ORDERS },
  '/api/supply/orders?path=outside_process&status=open': { body: SUPPLY_ORDERS_OSP_OPEN },
  '/api/supply/examples': { body: SUPPLY_EXAMPLES },
  '/api/supply/lot?lot=LOT-RM0006-001': { body: SUPPLY_LOT },
  '/api/supply/lot?osp=OSP-00084': { body: SUPPLY_OSP_OPEN },
}

const where = () => window.location.pathname + window.location.search
const gets = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.map(([u]) => u)
const notice = () => screen.getByRole('note', { name: 'Simulated / synthetic demo data' })
const card = (key: string) => document.querySelector(`[data-path-card="${key}"]`) as HTMLElement

function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

describe('Supply: the overview', () => {
  it('lights its menu entry and shows the synthetic notice with the reply\'s note', async () => {
    openApp('/supply')
    expect(await screen.findByRole('heading', { level: 1, name: 'Supply' })).toBeInTheDocument()
    const menu = within(screen.getByRole('navigation', { name: 'Main menu' }))
    expect(menu.getByRole('link', { name: 'Supply' })).toHaveAttribute('aria-current', 'page')
    await waitFor(() => expect(notice()).toHaveTextContent(SUPPLY_OVERVIEW.note))
    expect(await screen.findByRole('list', { name: 'Totals' })).toHaveTextContent('Supplier lots182')
  })

  it('one card per path: lots, POs, receipts, rejections, outside processing and invoices', async () => {
    openApp('/supply')
    await screen.findByRole('region', { name: 'Supply paths' })
    expect([...document.querySelectorAll('[data-path-card]')].map((c) => c.getAttribute('data-path-card'))).toEqual(['buy', 'outside_process', 'direct'])
    expect(within(card('buy')).getByRole('heading', { name: 'Buy completed part' })).toBeInTheDocument()
    expect(within(card('outside_process')).getByRole('heading', { name: 'Our material for outside processing' })).toBeInTheDocument()
    expect(within(card('direct')).getByRole('heading', { name: 'Direct delivery to subcontractor' })).toBeInTheDocument()

    const buy = card('buy')
    expect(buy).toHaveTextContent('Lots100')
    expect(buy).toHaveTextContent('Rejections3')
    expect(buy).not.toHaveTextContent('Held at vendor') // no outside processing on this path
    const osp = card('outside_process')
    expect(osp).toHaveTextContent('Outside processing sent28,039')
    expect(osp).toHaveTextContent('Returned26,400')
    expect(osp).toHaveTextContent('Loss at vendor139')
    expect(osp).toHaveTextContent('Held at vendor1,500')
    expect(osp).toHaveTextContent('2 open orders')
    expect(osp).toHaveTextContent('Synthetic Heat Treater 01 - stress relief (Stress relieving, 4-8 days)')
    expect(osp).toHaveTextContent('Invoices84')
  })

  it('vendor-held stock: per vendor and item, the open orders with the overdue ones marked', async () => {
    openApp('/supply')
    const table = await screen.findByRole('table', { name: 'Vendor-held stock' })
    expect(within(table).getAllByRole('row')).toHaveLength(1 + 4)
    const casing = table.querySelector('[data-held="SUB01-RM0006"]') as HTMLElement
    expect(casing).toHaveTextContent('1,200')
    expect(casing.querySelector('[data-open-order="OSP-00084"] [data-overdue]')).toHaveTextContent('Overdue')
    expect(table.querySelector('[data-open-order="OSP-00085"] [data-overdue]')).toBeNull()
    expect(within(casing).getByRole('link', { name: 'OSP-00084' })).toHaveAttribute('href', '/supply?osp=OSP-00084')
    expect(table.querySelectorAll('[data-overdue]')).toHaveLength(2)
  })

  it('the reconciliation checks and the three-way-match differences', async () => {
    openApp('/supply')
    const checks = await screen.findByRole('list', { name: 'Supply checks' })
    expect(within(checks).getAllByRole('listitem')).toHaveLength(10)
    expect(checks.parentElement!.querySelector('[data-check-summary]')).toHaveTextContent('10 OK · 0 failed · 0 not checked')
    expect(checks.querySelector('[data-check="three_way_match"]')).toHaveTextContent('268 checked')

    expect(screen.getByRole('heading', { name: 'Differences (74, the first 6 shown)' })).toBeInTheDocument()
    const diffs = screen.getByRole('table', { name: 'Three-way match differences' })
    expect(within(diffs).getAllByRole('row')).toHaveLength(1 + 6)
    expect(diffs).toHaveTextContent('4 lost at the vendor (Bar bent during annealing), not billed')
    expect(document.querySelector('[data-tile="Matched"]')).toHaveTextContent('194')
  })

  it('the orders list: path and status filters go into the address', async () => {
    const fetch = openApp('/supply')
    const po = await screen.findByRole('table', { name: 'Purchase order lines' })
    expect(within(po).getAllByRole('row')).toHaveLength(1 + 8)
    expect(document.querySelector('[data-po-count]')).toHaveTextContent('Purchase order lines: 272 (the newest 8 shown)')

    const filters = within(screen.getByRole('form', { name: 'Order filters' }))
    fireEvent.change(filters.getByLabelText('Path'), { target: { value: 'outside_process' } })
    expect(where()).toBe('/supply?path=outside_process')
    fireEvent.change(filters.getByLabelText('Status'), { target: { value: 'open' } })
    expect(where()).toBe('/supply?path=outside_process&status=open')
    await waitFor(() => expect(document.querySelector('[data-po-count]')).toHaveTextContent('Purchase order lines: 4'))
    expect(gets(fetch)).toContain('/api/supply/orders?path=outside_process&status=open')
    expect(card('outside_process')).toHaveClass('ring-2')
    const osp = screen.getByRole('table', { name: 'Outside-processing orders' })
    expect(within(osp).getByRole('link', { name: 'OSP-00085' })).toHaveAttribute('href', '/supply?osp=OSP-00085')
  })

  it('a path card opens that path\'s orders', async () => {
    openApp('/supply')
    await screen.findByRole('region', { name: 'Supply paths' })
    fireEvent.click(within(card('buy')).getByRole('link', { name: 'Show the orders of this path' }))
    expect(where()).toBe('/supply?path=buy')
    expect(await within(card('buy')).findByRole('link', { name: 'Show the orders of every path' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('the examples: one complete transaction per path and the open orders at a vendor', async () => {
    openApp('/supply')
    const done = await screen.findByRole('list', { name: 'Complete transactions' })
    const examples = within(done).getAllByRole('listitem').filter((li) => li.hasAttribute('data-example'))
    expect(examples.map((li) => li.getAttribute('data-example'))).toEqual(['buy', 'outside_process', 'direct'])
    const buySteps = within(examples[0]).getByRole('list', { name: 'Steps of Buy completed part' })
    expect(within(buySteps).getAllByRole('listitem').map((li) => li.getAttribute('data-step'))).toEqual([
      'Purchase order (material)', 'Supplier delivery to us', 'Incoming inspection', 'Rejected - returned to supplier', 'Material invoice'])
    expect(examples[0]).toHaveTextContent('Example with a rejection at incoming inspection.')
    expect(within(examples[1]).getByRole('link', { name: 'Open the whole chain with its checks and records' })).toHaveAttribute('href', '/supply?lot=LOT-RM0006-001')

    const open = screen.getByRole('list', { name: 'Open orders at a vendor' })
    expect(within(open).getAllByRole('listitem').filter((li) => li.hasAttribute('data-example')).map((li) => li.getAttribute('data-example')))
      .toEqual(['open-outside_process', 'open-direct'])
    expect(open).toHaveTextContent('Open - material still at the vendor')
  })
})

describe('Supply: one lot or order', () => {
  it('a lot: the steps with owner and location after each, the current state and the checks', async () => {
    openApp('/supply?lot=LOT-RM0006-001')
    const steps = await screen.findByRole('list', { name: 'Steps' })
    expect(document.querySelector('[data-supply-page]')).toHaveAttribute('data-supply-page', 'chain')
    expect(notice()).toHaveTextContent(SUPPLY_LOT.note)
    expect(document.querySelector('[data-chain="LOT-RM0006-001"]')).toHaveTextContent('Our material for outside processing')
    expect(document.querySelector('[data-chain="LOT-RM0006-001"]')).toHaveTextContent('Received as a lot')

    const items = within(steps).getAllByRole('listitem')
    expect(items).toHaveLength(SUPPLY_LOT.steps.length)
    const dispatch = items.find((li) => li.getAttribute('data-step') === 'Dispatch to vendor') as HTMLElement
    expect(dispatch).toHaveTextContent('DC-00003')
    expect(dispatch.querySelector('[data-owner]')).toHaveAttribute('data-owner', 'SS Manufacturing')
    expect(dispatch.querySelector('[data-location]')).toHaveAttribute('data-location', 'SUB01')
    const loss = items.find((li) => li.getAttribute('data-step') === 'Loss at vendor') as HTMLElement
    expect(loss).toHaveTextContent('Location Scrapped at vendor')
    const invoice = items.find((li) => li.getAttribute('data-step') === 'Material invoice') as HTMLElement
    expect(invoice).toHaveTextContent('Owner and location do not change')

    const current = document.querySelector('[data-current]') as HTMLElement
    expect(current).toHaveTextContent('OwnerSS Manufacturing')
    expect(current).toHaveTextContent('LocationRM-STORE')
    expect(current).toHaveTextContent('Quantity600 EA')

    const checks = screen.getByRole('list', { name: 'Chain checks' })
    expect(within(checks).getAllByRole('listitem')).toHaveLength(5)
    expect(checks).toHaveTextContent('Sent = returned + loss + held')
    expect(screen.getByRole('table', { name: 'Invoices' })).toHaveTextContent('SINV-00009')
    expect(screen.getByRole('table', { name: 'Stock moves' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('link', { name: 'Back to the supply overview' }))
    expect(where()).toBe('/supply')
    await screen.findByRole('table', { name: 'Vendor-held stock' })
  })

  it('an open outside-processing order: the material is still at the vendor, not a lot yet', async () => {
    openApp('/supply?osp=OSP-00084')
    await screen.findByRole('list', { name: 'Steps' })
    const header = document.querySelector('[data-chain="OSP-00084"]') as HTMLElement
    expect(header).toHaveTextContent('Open - material still at the vendor')
    const current = document.querySelector('[data-current]') as HTMLElement
    expect(current).toHaveTextContent('LocationSUB01')
    expect(current).toHaveTextContent('At vendor (stress relieving), not a lot yet')
    const steps = within(screen.getByRole('list', { name: 'Steps' })).getAllByRole('listitem')
    expect(steps[steps.length - 1]).toHaveTextContent('still at the vendor')
  })

  it('the box opens a lot or an order by its number, and says what it needs', async () => {
    openApp('/supply')
    const form = within(await screen.findByRole('form', { name: 'Open a lot or order' }))
    const box = form.getByLabelText('Supplier lot or outside-processing order')
    fireEvent.change(box, { target: { value: 'FL-TP-0001' } })
    fireEvent.click(form.getByRole('button', { name: 'Open' }))
    expect(form.getByRole('alert')).toHaveTextContent('Type a supplier lot like LOT-RM0011-004')
    expect(where()).toBe('/supply')

    fireEvent.change(box, { target: { value: 'osp-00084' } })
    fireEvent.click(form.getByRole('button', { name: 'Open' }))
    expect(where()).toBe('/supply?osp=OSP-00084')
    expect(await screen.findByRole('list', { name: 'Steps' })).toBeInTheDocument()
  })
})

describe('Supply: not ready and errors', () => {
  it('before the records are generated: the text and the command, on every part', async () => {
    const notReady = { body: SUPPLY_NOT_READY }
    openApp('/supply', {
      ...REPLIES, '/api/supply': notReady, '/api/supply/orders': notReady, '/api/supply/examples': notReady,
    })
    const cards = await screen.findAllByRole('heading', { name: 'The supply records are not generated yet' })
    expect(cards).toHaveLength(3)
    const box = cards[0].closest('[data-demo-not-ready]') as HTMLElement
    expect(box).toHaveTextContent(SUPPLY_NOT_READY.not_ready!.text)
    expect(box.querySelector('[data-command]')).toHaveTextContent('python ml/supply_demo.py')
    expect(box).toHaveTextContent('Missing tables: sim_subcontractors')
    expect(notice()).toHaveTextContent(SUPPLY_NOT_READY.note)
    expect(screen.queryByRole('table', { name: 'Vendor-held stock' })).not.toBeInTheDocument()
  })

  it('a lot before the records are generated, and an unknown lot (404)', async () => {
    openApp('/supply?lot=LOT-RM0006-001', {
      ...REPLIES,
      '/api/supply/lot?lot=LOT-RM0006-001': { body: SUPPLY_LOT_NOT_READY },
      '/api/supply/lot?lot=LOT-NOPE-001': { status: 404, body: { detail: 'Supplier lot LOT-NOPE-001 is not in the supply records.' } },
    })
    expect(await screen.findByRole('heading', { name: 'The supply records are not generated yet' })).toBeInTheDocument()

    window.history.pushState(null, '', '/supply?lot=LOT-NOPE-001')
    window.dispatchEvent(new PopStateEvent('popstate'))
    expect(await screen.findByText('Supplier lot LOT-NOPE-001 is not in the supply records.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})
