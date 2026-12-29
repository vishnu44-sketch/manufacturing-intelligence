// 28-Dec: the Part prices (/cost/prices): staff only, groups / search, one price changed with its history,
// a price somebody else changed first (409), wrong prices, a change that is not saved, and the way there from
// the Cost Estimator and from a price field.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { CostPrice } from '../costTypes'
import { StaffContext } from '../staff'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { BEARING, IRON, LIST, URL_OF, server } from '../test/priceListReplies'
import { MARKET, plain, replies as pumpReplies } from '../test/pumpReplies'
import { ASHA, BOSS, renderAt } from '../test/render'
import { PRICE_LABELS } from '../test/priceWords'
import { MachineRatesLink, PriceUnderField } from './costPrice'
import PriceListPage from './PriceListPage'
import { priceOf } from './PriceListPanel'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const names = () => [...document.querySelectorAll('[data-price-row]')].map((r) => r.querySelector('.font-medium')?.textContent)
const row = () => document.querySelector('[data-price-row="bought|25"]') as HTMLElement
const panel = () => screen.queryByRole('dialog', { name: BEARING.plain_name })
const price = () => screen.getByLabelText('Price (INR per piece)')
const saveButton = () => screen.getByRole('button', { name: 'Save' })
const type = (field: HTMLElement, value: string) => fireEvent.change(field, { target: { value } })

async function openList(replies: Replies = server().replies, q = '') {
  const fetch = fakeFetch(replies)
  renderAt('/cost/prices', <PriceListPage q={q} />)
  await waitFor(() => expect(names().length).toBeGreaterThan(0))
  return fetch
}
async function openBearing(replies?: Replies) {
  const fetch = await openList(replies)
  fireEvent.click(row())
  await screen.findByText(/Not changed yet|per piece/, { selector: 'p' })
  return fetch
}

describe('Part prices: the list', () => {
  it('shows every price by group, only the plain name, price and date; a group and the search filter it', async () => {
    await openList()
    expect(names()).toEqual(['Ball bearing 6206', 'Electric motor 7.5 kW, 4-pole', 'Grey cast iron (FC200)', 'Turning (CNC lathe)'])
    expect(document.querySelector('[data-price-row="bought|7"]')).toHaveTextContent('INR 52,738.00 per piece23-Dec-2026')
    expect(document.querySelector('[data-price-row="material_rate|25"]')).toHaveTextContent('INR 84.00 per kg27-Dec-2026')
    expect(document.body.textContent).not.toMatch(PRICE_LABELS)
    expect(document.body.textContent).not.toMatch(/market|to be confirmed/i)

    fireEvent.click(screen.getByRole('button', { name: 'Machine work (per hour)' }))
    expect(names()).toEqual(['Turning (CNC lathe)'])
    fireEvent.click(screen.getByRole('button', { name: 'All' }))
    type(screen.getByLabelText('Search the part prices'), '6206 BALL')
    expect(names()).toEqual([BEARING.plain_name])
    type(screen.getByLabelText('Search the part prices'), 'smoothly DEEP-GROOVE') // a plain and a technical word
    expect(names()).toEqual([BEARING.plain_name])
    expect(row()).not.toHaveTextContent(/Deep-groove|30 x 62/)
    type(screen.getByLabelText('Search the part prices'), 'nothing like it')
    expect(screen.getByText('No price found.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show all prices' }))
    expect(names()).toHaveLength(4)
    expect(document.body.textContent).not.toMatch(/\b(demo|simulated|synthetic|sample)\b/i)
  })

  it('opens with the search or the group of its address', async () => {
    await openList(undefined, 'bearing 6206')
    expect(names()).toEqual([BEARING.plain_name])
    cleanup()
    renderAt('/cost/prices', <PriceListPage start="material_rate" />)
    await waitFor(() => expect(names()).toEqual([IRON.plain_name]))
  })

  it('opens the one price its address names; an unknown one leaves the group', async () => {
    fakeFetch({ ...server().replies, [URL_OF(IRON)]: { body: { row: IRON, history: [] } } })
    const shown = renderAt('/cost/prices', <PriceListPage start="material_rate:25" />) // the bearing has the id 25 too
    expect(await screen.findByRole('dialog', { name: IRON.plain_name })).toBeInTheDocument()
    expect(names()).toEqual([IRON.plain_name])
    shown.unmount()
    renderAt('/cost/prices', <PriceListPage start="material_rate:999" />)
    await waitFor(() => expect(names()).toEqual([IRON.plain_name]))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('says when the list cannot be read and tries again', async () => {
    let down = true
    fakeFetch({ '/api/cost/price-list': () => (down ? { status: 503, body: { detail: 'The prices are not available now.' } } : { body: LIST }) })
    renderAt('/cost/prices', <PriceListPage />)
    expect(await screen.findByText('The prices are not available now.')).toBeInTheDocument()
    down = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(names()).toHaveLength(4))
  })

  it('a 403 of the server is "no access"', async () => {
    fakeFetch({ '/api/cost/price-list': { status: 403, body: { detail: 'Only administrators.' } } })
    renderAt('/cost/prices', <PriceListPage />)
    expect(await screen.findByText('You do not have access to this page')).toBeInTheDocument()
  })
})

describe('Part prices: one price', () => {
  it('shows the range and where it was read; nothing to save at first', async () => {
    await openBearing()
    expect(panel()).toHaveTextContent('Range: INR 414.00 to INR 790.00')
    expect(panel()).toHaveTextContent('Read on 23-Dec-2026')
    const link = screen.getByRole('link', { name: /Bearing shop/ })
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(saveButton()).toBeDisabled()
    expect(within(panel()!).getByRole('heading', { name: 'Where this price came from' })).toBeInTheDocument()
    expect(within(panel()!).queryByRole('switch')).toBeNull()
    expect(within(panel()!).getByRole('region', { name: 'Technical details' })).toHaveTextContent(`${BEARING.name}${BEARING.specification}`)
    expect(panel()!.textContent).not.toMatch(/market|confirmed/i)
  })

  it('saves a price with a note: the row, the history and where it came from follow', async () => {
    const fetch = await openBearing()
    type(price(), '1,430.5')
    type(screen.getByLabelText('Note (optional)'), ' Supplier quote ')
    fireEvent.click(saveButton())
    expect(await screen.findByText('Saved. Every pump now uses INR 1,430.50.')).toBeInTheDocument()
    expect(callsTo(fetch, URL_OF(BEARING))).toEqual([{ updated_at: null, price: 1430.5, note: 'Supplier quote' }])
    const line = within(screen.getByRole('list', { name: 'Earlier prices' })).getByRole('listitem')
    expect(line).toHaveTextContent(/^INR 421.00toINR 1,430.50Supplier quoteBoss · 28-Dec-2026, 6:00 PM$/)
    expect(row()).toHaveTextContent('INR 1,430.50 per piece28-Dec-2026')
    const from = screen.getByRole('region', { name: 'Where this price came from' })
    for (const text of ['Typed by Boss on 28-Dec-2026', 'Found on the web: INR 421.00 per piece']) expect(from).toHaveTextContent(text)
    expect(panel()!.textContent).not.toMatch(/market|confirmed/i)
    expect(screen.getByLabelText('Note (optional)')).toHaveValue('')
    fireEvent.click(within(panel()!).getAllByRole('button', { name: 'Close' })[0])
    expect(panel()).toBeNull()
  })

  it('a save never takes the status of a row away: a confirmed one goes on as confirmed, a note alone says nothing of it', async () => {
    const fetch = fakeFetch({ ...server().replies, [URL_OF(IRON)]: { body: { row: IRON, history: [
      { id: 1, changed_at: IRON.updated_at!, by: 'Asha Rao', old_price: 84, new_price: 84, old_status: 'to_confirm', old_status_name: 'To be confirmed',
        new_status: 'confirmed', new_status_name: 'Confirmed price', note: '' }] } } })
    renderAt('/cost/prices', <PriceListPage start="material_rate:25" />)
    await screen.findByText('Not changed yet.') // the price is the same: no earlier one
    type(screen.getByLabelText('Price (INR per kg)'), '90')
    fireEvent.click(saveButton())
    await screen.findByText(/^Saved/)
    type(screen.getByLabelText('Note (optional)'), 'Asked again')
    fireEvent.click(saveButton())
    await waitFor(() => expect(callsTo(fetch, URL_OF(IRON))).toEqual([
      { updated_at: IRON.updated_at, price: 90, confirmed: true }, { updated_at: IRON.updated_at, note: 'Asked again' }]))
  })

  it('somebody else was first: it says so with the price now, keeps the typed one, and saves after that', async () => {
    const s = server()
    const fetch = await openBearing(s.replies)
    type(price(), '430')
    s.other(435)
    fireEvent.click(saveButton())
    expect(await screen.findByText(/Somebody else changed this price. It is now INR 435.00/)).toBeInTheDocument()
    expect(price()).toHaveValue('430')
    expect(row()).toHaveTextContent('INR 435.00')
    fireEvent.click(saveButton())
    await screen.findByText('Saved. Every pump now uses INR 430.00.')
    expect(callsTo(fetch, URL_OF(BEARING)).map((c) => c.updated_at)).toEqual([null, '2026-12-28T18:00:00+05:30'])
  })

  it('refuses a bad price before it is sent, and shows why the server refused one', async () => {
    const s = server()
    const good = s.replies[URL_OF(BEARING)] as (init?: RequestInit) => { body: unknown }
    const fetch = await openBearing({ ...s.replies,
      [URL_OF(BEARING)]: (init) => (init?.method === 'POST' ? { status: 400, body: { detail: 'The price is too large.' } } : good(init)) })
    for (const bad of ['', '0', '-5', 'abc', '4.567']) {
      type(price(), bad)
      fireEvent.click(saveButton())
      expect(screen.getByText('Type a price above 0, with at most 2 decimals.')).toBeInTheDocument()
      expect(price()).toHaveAttribute('aria-invalid', 'true')
    }
    expect(callsTo(fetch, URL_OF(BEARING))).toEqual([])
    type(price(), '99999999999')
    fireEvent.click(saveButton())
    expect(await screen.findByText('The price is too large.')).toBeInTheDocument()
    expect(price()).toHaveValue('99999999999')
  })

  it('a change that is not saved stays after a stray click or Escape, until it is discarded', async () => {
    const fetch = await openBearing()
    type(price(), '430')
    fireEvent.click(document.querySelector('[data-price-panel]')!) // beside the panel
    expect(screen.getByText('Your change is not saved.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Keep editing' }))
    expect(price()).toHaveValue('430')
    fireEvent.keyDown(panel()!, { key: 'Escape' })
    fireEvent.click(await screen.findByRole('button', { name: 'Discard' }))
    expect(panel()).toBeNull()
    expect(callsTo(fetch, URL_OF(BEARING))).toEqual([])
    fireEvent.click(row()) // without a change it closes at once
    fireEvent.click(document.querySelector('[data-price-panel]')!)
    expect(panel()).toBeNull()
  })

  it('reads a price as people type it', () => {
    expect(['52,738.00', ' 80 ', '96.5', '1e3', '0.001', '0'].map(priceOf)).toEqual([52738, 80, 96.5, null, null, null])
  })
})

describe('Part prices: the way there', () => {
  const site = (me = BOSS): Replies => pumpReplies({ ...server().replies, '/api/me': { body: me } })

  it('staff: a button on the Cost Estimator opens it, and the path goes back', async () => {
    fakeFetch(site())
    window.history.pushState(null, '', '/cost')
    render(<App />)
    fireEvent.click(await screen.findByRole('link', { name: 'Part prices' }))
    expect(await screen.findByRole('heading', { name: 'Part prices' })).toBeInTheDocument()
    expect(window.location.pathname).toBe('/cost/prices')
    await waitFor(() => expect(names()).toHaveLength(4))
    const path = within(screen.getByRole('navigation', { name: 'Cost Estimator path' }))
    expect(path.getByText('Part prices')).toHaveAttribute('aria-current', 'page')
    act(() => fireEvent.click(path.getByRole('link', { name: 'Cost Estimator' })))
    await waitFor(() => expect(window.location.pathname).toBe('/cost'))
  })

  it('not staff: no button, and the address says "no access" without reading a price', async () => {
    const fetch = fakeFetch(site(ASHA))
    window.history.pushState(null, '', '/cost')
    const shown = render(<App />)
    await waitFor(() => expect(document.querySelector('[data-cost-section="part"]')).not.toBeNull())
    expect(screen.queryByRole('link', { name: 'Part prices' })).toBeNull()
    shown.unmount()
    window.history.pushState(null, '', '/cost/prices')
    render(<App />)
    expect(await screen.findByText('You do not have access to this page')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/cost/price-list', 'GET')).toEqual([])
  })

  it('under a price field: the link for staff only, never for a typed price', () => {
    const listed: CostPrice = { ...MARKET, list: { group: 'bought', id: 25 } }
    const show = (staff: boolean, p: CostPrice) => {
      cleanup()
      renderAt('/cost/pump/5/parts/2', <StaffContext value={staff}><PriceUnderField price={p} auto={listed} onReset={() => {}} /></StaffContext>)
      return screen.queryByRole('link', { name: 'Open in Part prices' })
    }
    expect(show(false, listed)).toBeNull()
    expect(document.querySelector('[data-price-line]')).toBeNull()
    expect(show(true, plain('own', 'Your price', 5))).toBeNull()
    expect(screen.getByRole('button', { name: 'Go back to INR 421.00' })).toBeInTheDocument()
    const link = show(true, listed)!
    expect(screen.queryByRole('button')).toBeNull()
    expect(document.body.textContent).not.toMatch(PRICE_LABELS)
    fireEvent.click(link)
    expect(window.location.pathname + window.location.search).toBe('/cost/prices?group=bought%3A25')
  })

  it('the machine rates lead staff to their rows, others see nothing', () => {
    const op = (id: number) => ({ rate_list: { group: 'machine_rate' as const, id } })
    const href = (staff: boolean, operations: Parameters<typeof MachineRatesLink>[0]['operations']) => {
      cleanup()
      renderAt('/cost/pump/5/parts/1', <StaffContext value={staff}><MachineRatesLink operations={operations} /></StaffContext>)
      return screen.queryByRole('link', { name: 'Open in Part prices' })?.getAttribute('href')
    }
    expect(href(true, [op(1), op(2)])).toBe('/cost/prices?group=machine_rate')
    expect(href(true, [op(3)])).toBe('/cost/prices?group=machine_rate%3A3')
    expect(href(true, [{}])).toBeUndefined() // an older server
    expect(href(false, [op(1)])).toBeUndefined()
    expect(document.body.textContent).toBe('')
  })
})
