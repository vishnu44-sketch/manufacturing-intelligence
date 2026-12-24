// 23-Dec: a whole pump on the Cost Estimator: several files (or one file with many bodies) open the pump's page; its two
// buttons "Full pump" and "Parts"; every page has its own address (a refresh opens it again), a Back button and a path;
// the total says when it is not complete; one part's choices; "Your pumps"; what the page assistant is told.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { pumpLayout } from '../charts/pumpLayout'
import type { CostPumpPart } from '../costTypes'
import { RouterProvider } from '../router'
import { callsTo, fakeFetch } from '../test/fakeFetch'
import { MARKET, MODEL, PUMP, SHAFT, WHOLE, partReply, plain, replies } from '../test/pumpReplies'
import { renderAt } from '../test/render'
import { renderers, resetThree } from '../test/fakeThree'
import { pumpHelpContext } from './CostPumpPage'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('three', async (importOriginal) => ({
  ...(await importOriginal<typeof import('three')>()), WebGLRenderer: (await import('../test/fakeThree')).FakeWebGLRenderer,
}))
vi.mock('three/examples/jsm/controls/OrbitControls.js', () => import('../test/fakeThree'))

const DEMO_WORDS = /\b(demo|simulated|simulation|synthetic|sample|generated|real data)\b/i
const at = () => window.location.pathname
const page = () => document.querySelector<HTMLElement>('[data-pump-page]')
const tile = (label: string) => document.querySelector<HTMLElement>(`[data-tile="${label}"]`)

beforeEach(() => resetThree())

describe('a whole pump', () => {
  it('several files chosen together are sent as one pump and open its page with the two buttons', async () => {
    const fetch = fakeFetch(replies({
      '/api/cost/pumps': (init) => (init?.method === 'POST' ? { status: 201, body: { pump: { id: 5, name: 'GX pump', bodies: 4, parts: 3 } } } : { body: { pumps: [], kept: 10 } }),
    }))
    renderAt('/cost', <App />)
    const box = await screen.findByTestId('step-file')
    expect(box).toHaveAttribute('multiple')
    fireEvent.change(box, { target: { files: [new File(['ISO-10303-21;'], 'a.step'), new File(['ISO-10303-21;'], 'b.stp')] } })
    await waitFor(() => expect(at()).toBe('/cost/pump/5'))
    const sent = fetch.mock.calls.find(([url, init]) => url === '/api/cost/pumps' && init?.method === 'POST')?.[1]?.body as unknown as FormData
    expect(sent.getAll('files').map((f) => (f as File).name)).toEqual(['a.step', 'b.stp'])
    expect(await screen.findByRole('link', { name: /^Full pump/ })).toHaveAttribute('href', '/cost/pump/5/full')
    expect(screen.getByRole('link', { name: /^Parts/ })).toHaveAttribute('href', '/cost/pump/5/parts')
  })

  it('one file with many bodies opens the pump too; a wrong file among several is named', async () => {
    fakeFetch(replies({ '/api/cost/step': { body: { pump: { id: 5, name: 'GX pump', bodies: 4, parts: 3 } } } }))
    renderAt('/cost', <App />)
    const box = await screen.findByTestId('step-file')
    fireEvent.change(box, { target: { files: [new File(['x'], 'a.step'), new File(['x'], 'b.pdf')] } })
    expect(await screen.findByRole('alert')).toHaveTextContent('b.pdf is not a STEP file')
    fireEvent.change(box, { target: { files: [new File(['ISO-10303-21;'], 'pump.step')] } })
    await waitFor(() => expect(at()).toBe('/cost/pump/5'))
  })

  it('goes from the pump to its parts to one part, and Back goes the same way back', async () => {
    fakeFetch(replies())
    renderAt('/cost/pump/5', <App />)
    fireEvent.click(await screen.findByRole('link', { name: /^Parts/ }))
    expect(at()).toBe('/cost/pump/5/parts')
    const cards = within(await screen.findByRole('list', { name: 'Parts of the pump' })).getAllByRole('listitem')
    expect(cards).toHaveLength(3)
    expect(cards[0]).toHaveTextContent('Drive shaft')
    expect(cards[0]).toHaveTextContent('RM0002 · Shaft FC200 type 2')
    expect(cards[1]).toHaveTextContent('× 2')
    expect(cards[1]).toHaveTextContent('Not costed yet')
    fireEvent.click(within(cards[0]).getByRole('link'))
    expect(at()).toBe('/cost/pump/5/parts/1')
    expect(await screen.findByRole('button', { name: 'View in 3D' })).toBeInTheDocument()
    const path = screen.getByRole('navigation', { name: 'Cost Estimator path' })
    expect(within(path).getAllByRole('link').map((a) => a.textContent)).toEqual(['Cost Estimator', 'GX pump', 'Parts'])
    fireEvent.click(screen.getByRole('button', { name: 'Back' }))
    await waitFor(() => expect(at()).toBe('/cost/pump/5/parts'))
    fireEvent.click(screen.getByRole('button', { name: 'Back' }))
    await waitFor(() => expect(at()).toBe('/cost/pump/5'))
    expect(await screen.findByRole('link', { name: /^Full pump/ })).toBeInTheDocument()
  })

  it('a part opened from the full pump goes back to the full pump, and its path says so', async () => {
    fakeFetch(replies())
    renderAt('/cost/pump/5', <App />)
    fireEvent.click(await screen.findByRole('link', { name: /^Full pump/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Show parts' }))
    fireEvent.click(within(screen.getByRole('list', { name: 'Parts on the pump' })).getByRole('button', { name: /^Drive shaft/ }))
    fireEvent.click(screen.getByRole('link', { name: 'Open part' }))
    expect(at()).toBe('/cost/pump/5/parts/1')
    const path = await screen.findByRole('navigation', { name: 'Cost Estimator path' })
    expect(within(path).getAllByRole('link').map((a) => a.textContent)).toEqual(['Cost Estimator', 'GX pump', 'Full pump'])
    fireEvent.click(screen.getByRole('button', { name: 'Back' }))
    await waitFor(() => expect(at()).toBe('/cost/pump/5/full'))
    expect(await screen.findByRole('button', { name: 'Show parts' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back' }))
    await waitFor(() => expect(at()).toBe('/cost/pump/5'))
  })

  it.each([['/cost/pump/5/full', 'full'], ['/cost/pump/5/parts', 'parts'], ['/cost/pump/5/parts/2', 'part']])(
    'a refresh of %s opens the same page; Back goes one step up', async (address, view) => {
      fakeFetch(replies())
      renderAt(address, <App />)
      await waitFor(() => expect(page()).toHaveAttribute('data-pump-page', view))
      await screen.findByRole('link', { name: 'GX pump' })
      fireEvent.click(screen.getByRole('button', { name: 'Back' }))
      expect(at()).toBe(view === 'part' ? '/cost/pump/5/parts' : '/cost/pump/5')
    })

  it('says the total is not complete and what is missing, and is plain once it is', async () => {
    fakeFetch(replies({ '/api/cost/pumps/5/prices': { body: WHOLE } }))
    renderAt('/cost/pump/5/parts', <App />)
    expect(await screen.findByText(/The total is not complete - 2 of 3 parts have no cost yet/)).toBeInTheDocument()
    expect(tile('Estimated cost per pump so far')).toHaveTextContent('INR 320.00')
    expect(tile('Estimated cost per pump so far')).toHaveTextContent('not complete: 1 of 3 parts costed')
    const missing = screen.getByRole('list', { name: 'Parts without a cost' })
    expect(within(missing).getByRole('link', { name: 'Ball bearing' })).toHaveAttribute('href', '/cost/pump/5/parts/2')
    fireEvent.click(screen.getByRole('button', { name: /Use the market price for 1 bought part/ }))
    await waitFor(() => expect(tile('Estimated cost per pump')).toHaveTextContent('INR 1,200.00'))
    expect(tile('Estimated cost per pump')).toHaveTextContent('made INR 320.00 · bought INR 880.00')
    expect(tile('Estimated cost for 10 pumps')).toHaveTextContent('INR 12,000.00')
    expect(screen.queryByText(/not complete/)).toBeNull()
  })

  it('shows the full pump with its views, its 3D model and the number of pumps made together', async () => {
    const fetch = fakeFetch(replies({ '/api/cost/pumps/5': (init) => ({ body: init?.method === 'POST' ? { ...PUMP, batch_qty: 40 } : PUMP }) }))
    renderAt('/cost/pump/5/full', <App />)
    for (const name of ['Front', 'Top', 'Side']) expect(await screen.findByAltText(`${name} view of GX pump`)).toBeInTheDocument()
    await waitFor(() => expect(renderers).toHaveLength(1))
    expect(screen.queryByRole('list', { name: 'The parts by colour' })).toBeNull() // the names are in the parts list
    expect(document.querySelector('[data-side-by-side]')).toBeNull()
    const field = screen.getByLabelText('Pumps made together')
    fireEvent.change(field, { target: { value: '0' } })
    fireEvent.blur(field)
    expect(screen.getByText('A whole number from 1')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/cost/pumps/5')).toEqual([])
    fireEvent.change(field, { target: { value: '40' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, '/api/cost/pumps/5')).toEqual([{ batch_qty: 40 }]))
    await waitFor(() => expect(tile('Estimated cost for 40 pumps so far')).toBeInTheDocument())
  })

  it('costs one made part, opens its 3D model and saves a choice at once', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/cost/pump/5/parts/1', <App />)
    expect(await screen.findByLabelText(/^Material(?! price)/)).toHaveValue('FC200')
    expect(tile('Total per part')).toHaveTextContent('INR 320.00')
    expect(screen.getByText('10 pumps × 1 per pump = a batch of 10')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'View in 3D' }))
    expect(await screen.findByRole('dialog', { name: /Drive shaft/ })).toBeInTheDocument()
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(screen.getByRole('button', { name: 'Buy' }))
    await waitFor(() => expect(callsTo(fetch, '/api/cost/pumps/5/parts/1')).toEqual([{ make_or_buy: 'buy' }]))
  })

  it('takes a typed price or the market one for a bought part, and shows why a choice was refused', async () => {
    let status = 400
    const fetch = fakeFetch(replies({
      '/api/cost/pumps/5/parts/2': (init) => (init?.method !== 'POST' ? { body: partReply(PUMP, 2) }
        : status === 400 ? { status, body: { detail: 'The unit price is too large.' } } : { body: partReply(WHOLE, 2) }),
    }))
    renderAt('/cost/pump/5/parts/2', <App />)
    const price = await screen.findByLabelText('Unit price (INR)')
    expect(screen.getByRole('alert')).toHaveTextContent('unit price')
    fireEvent.change(price, { target: { value: '9e99' } })
    fireEvent.blur(price)
    expect(await screen.findByText('The unit price is too large.')).toBeInTheDocument()
    status = 200
    fireEvent.click(screen.getByRole('button', { name: /Use the market price, INR 421.00/ }))
    await waitFor(() => expect(tile('In one pump')).toHaveTextContent('INR 842.00'))
    expect(callsTo(fetch, '/api/cost/pumps/5/parts/2').at(-1)).toEqual({ unit_price: null })
    expect(price).toHaveValue(421)
  })

  it('says once when the prices were read and how many are to be confirmed; every card has its label and note', async () => {
    fakeFetch(replies({ '/api/cost/pumps/5': { body: WHOLE } }))
    renderAt('/cost/pump/5/parts', <App />)
    expect(await screen.findByText('Prices read on 23-Dec-2026 · 9 market prices, 3 to be confirmed')).toBeInTheDocument()
    const cards = within(screen.getByRole('list', { name: 'Parts of the pump' })).getAllByRole('listitem')
    expect(cards[0]).toHaveTextContent('Material INR 80.00/kg')
    expect(within(cards[0]).getByRole('button', { name: /^Estimate, to be confirmed: Drive shaft/ })).toBeInTheDocument()
    expect(cards[0]).toHaveTextContent('no price for FC200 bar: casting price used')
    // the label opens its details, not the part
    const label = within(cards[1]).getByRole('button', { name: /^Market price: Ball bearing/ })
    fireEvent.pointerDown(label)
    fireEvent.focus(label)
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(label)
    const box = await screen.findByRole('dialog', { name: 'Market price: Ball bearing' })
    expect(at()).toBe('/cost/pump/5/parts')
    for (const text of ['Range found: INR 390.00 to INR 640.00', 'Read on 23-Dec-2026 · Before GST', 'Median of 3 shop prices.']) expect(box).toHaveTextContent(text)
    const links = within(box).getAllByRole('link')
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['https://example.com/6206', 'https://example.com/list'])
    for (const a of links) {
      expect(a).toHaveAttribute('target', '_blank')
      expect(a.getAttribute('rel')).toContain('noopener')
    }
    fireEvent.click(label)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('opens a price by keyboard: focus shows it, its links can be reached, Escape goes back to the label', async () => {
    fakeFetch(replies({ '/api/cost/pumps/5': { body: WHOLE } }))
    renderAt('/cost/pump/5/parts', <App />)
    const label = await screen.findByRole('button', { name: /^Market price: Ball bearing/ })
    act(() => label.focus())
    const box = await screen.findByRole('dialog', { name: 'Market price: Ball bearing' })
    expect(label).toHaveFocus()
    expect(label.compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy() // Tab goes on into it
    act(() => within(box).getAllByRole('link')[0].focus())
    expect(box).toBeInTheDocument()
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(label).toHaveFocus()
    act(() => label.blur())
    fireEvent.pointerEnter(label, { pointerType: 'mouse' })
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })

  it('a made part takes the person\'s own material price and gives the market price back', async () => {
    const own = { ...SHAFT, price: plain('own', 'Your price', 120), own_price: true }
    let row: CostPumpPart = SHAFT
    const fetch = fakeFetch(replies({
      '/api/cost/pumps/5/parts/1': (init) => {
        if (init?.method === 'POST') row = (JSON.parse(String(init.body)) as { own_rate_inr_kg: number | null }).own_rate_inr_kg ? own : SHAFT
        return { body: { ...partReply(PUMP, 1), part: row } }
      },
    }))
    renderAt('/cost/pump/5/parts/1', <App />)
    const field = await screen.findByLabelText(/^Material price \(INR\/kg\)/)
    expect(field).toHaveValue(80)
    fireEvent.change(field, { target: { value: '' } })
    fireEvent.blur(field)
    await waitFor(() => expect(field).toHaveValue(80)) // an empty field brings the found price back
    fireEvent.change(field, { target: { value: '120' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(await screen.findByText('Your price')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Use the estimate, INR 80.00' }))
    await waitFor(() => expect(screen.queryByText('Your price')).toBeNull())
    expect(callsTo(fetch, '/api/cost/pumps/5/parts/1')).toEqual([{ own_rate_inr_kg: null }, { own_rate_inr_kg: 120 }, { own_rate_inr_kg: null }])
    expect(screen.getAllByText('Our rate, to be confirmed').length).toBeGreaterThan(0)
  })

  it('lets the person choose the poles of a motor when no record says them', async () => {
    const motor = { ...WHOLE.parts[1], name: 'Electric motor', pole_choice: true, motor_poles: null, price: { ...MARKET, inr: 52738, notes: ['4-pole assumed'] } }
    const fetch = fakeFetch(replies({ '/api/cost/pumps/5/parts/2': { body: { ...partReply(WHOLE, 2), part: motor } } }))
    renderAt('/cost/pump/5/parts/2', <App />)
    expect(await screen.findByText('4-pole assumed')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '4-pole' })).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(screen.getByRole('button', { name: '2-pole' }))
    await waitFor(() => expect(callsTo(fetch, '/api/cost/pumps/5/parts/2')).toEqual([{ motor_poles: 2 }]))
  })

  it('a pump of someone else (or a deleted one) says so', async () => {
    fakeFetch(replies({ '/api/cost/pumps/9': { status: 404, body: { detail: 'Not found.' } } }))
    renderAt('/cost/pump/9/parts', <App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('This pump is not here any more')
  })

  it('lists the person\'s pumps on the Cost Estimator and deletes one only after asking', async () => {
    let pumps = [{ id: 5, name: 'GX pump', bodies: 4, parts: 3, source: 'assembly', created_at: '2026-12-23T10:00:00' }]
    const fetch = fakeFetch(replies({
      '/api/cost/pumps': () => ({ body: { pumps, kept: 10 } }),
      '/api/cost/pumps/5': (init) => { if (init?.method === 'DELETE') pumps = []; return { body: { deleted: true } } },
    }))
    renderAt('/cost', <App />)
    const list = await screen.findByRole('list', { name: 'Your pumps' })
    expect(within(list).getByRole('link', { name: 'GX pump' })).toHaveAttribute('href', '/cost/pump/5')
    fireEvent.click(within(list).getByRole('button', { name: 'Delete GX pump' }))
    expect(callsTo(fetch, '/api/cost/pumps/5', 'DELETE')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Delete this pump' }))
    await waitFor(() => expect(screen.queryByRole('list', { name: 'Your pumps' })).toBeNull())
    expect(callsTo(fetch, '/api/cost/pumps/5', 'DELETE')).toHaveLength(1)
  })

  it('uses no word about where the data comes from', async () => {
    fakeFetch(replies())
    renderAt('/cost/pump/5/parts/1', <App />)
    await screen.findByLabelText(/^Material(?! price)/)
    expect(document.body.textContent).not.toMatch(DEMO_WORDS)
    act(() => { window.history.pushState(null, '', '/cost/pump/5/full'); window.dispatchEvent(new PopStateEvent('popstate')) })
    await screen.findByAltText('Front view of GX pump')
    expect(document.body.textContent).not.toMatch(DEMO_WORDS)
  })
})

describe('the pump\'s pieces', () => {
  it('puts every body at its place', () => {
    const layout = pumpLayout(MODEL)!
    expect(layout.pieces.map((p) => [p.part, p.box])).toEqual([
      [1, { min: [0, 0, 0], max: [10, 10, 0] }], [2, { min: [90, 0, 5], max: [100, 10, 5] }], // a quarter turn, then moved
    ])
    expect([layout.size, layout.centre]).toEqual([[100, 10, 5], [50, 5, 2.5]])
    expect(pumpLayout({ ...MODEL, placements: [] })).toBeNull()
  })

  it('tells the page assistant the total, what is missing and the parts', () => {
    const text = (pumpHelpContext(PUMP, 'parts', null).summary ?? []).join('\n')
    expect(text).toContain('Cost of one pump: INR 320.00 - not complete, 1 of 3 parts costed')
    expect(text).toContain('material INR 80.00/kg: Estimate, to be confirmed, no price for FC200 bar: casting price used')
    expect(text).toContain('Not costed yet: Ball bearing (unit price); Part 3 (Make or Buy)')
    expect(pumpHelpContext(PUMP, 'part', SHAFT).selection).toMatchObject({ pump: 'GX pump', part: 'Drive shaft' })
  })

  it('an address that is no pump page is not found', async () => {
    fakeFetch(replies())
    window.history.pushState(null, '', '/cost/pump/5/full/2')
    render(<RouterProvider><App /></RouterProvider>)
    expect(await screen.findAllByText(/not found/i)).not.toHaveLength(0)
  })
})
