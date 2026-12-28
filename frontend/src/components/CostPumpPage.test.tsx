// 28-Dec: the full pump and every part open with the choice 2D drawing / 3D model, each a page of its own with the cost.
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

const path = async () => within(await screen.findByRole('navigation', { name: 'Cost Estimator path' }))
const steps = async () => [...(await path()).getAllByRole('link').map((a) => a.textContent), (await path()).getByText((_, el) => el?.getAttribute('aria-current') === 'page').textContent]
const back = () => fireEvent.click(screen.getByRole('button', { name: 'Back' }))
const unfold = async (name: RegExp) => fireEvent.click(await screen.findByRole('button', { name }))
const onDrawing = (draw: '2D drawing' | '3D model') => within(screen.getByRole('navigation', { name: '2D or 3D' })).getByRole('link', { name: draw })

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
    expect(await screen.findByRole('link', { name: /^3D model/ })).toHaveAttribute('href', '/cost/pump/5/parts/1/3d')
    expect(await steps()).toEqual(['Cost Estimator', 'GX pump', 'Parts', 'Drive shaft'])
    fireEvent.click(screen.getByRole('link', { name: /^2D drawing/ }))
    expect(at()).toBe('/cost/pump/5/parts/1/2d')
    expect(await steps()).toEqual(['Cost Estimator', 'GX pump', 'Parts', 'Drive shaft', '2D drawing'])
    back()
    await waitFor(() => expect(at()).toBe('/cost/pump/5/parts/1'))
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
    fireEvent.click(await screen.findByRole('link', { name: /^3D model/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Show parts' }))
    fireEvent.click(within(screen.getByRole('list', { name: 'Parts on the pump' })).getByRole('button', { name: /^Drive shaft/ }))
    fireEvent.click(screen.getByRole('link', { name: 'Open part' }))
    expect(at()).toBe('/cost/pump/5/parts/1')
    expect(await steps()).toEqual(['Cost Estimator', 'GX pump', 'Full pump', '3D model', 'Drive shaft'])
    fireEvent.click(await screen.findByRole('link', { name: /^2D drawing/ }))
    expect(await steps()).toEqual(['Cost Estimator', 'GX pump', 'Full pump', '3D model', 'Drive shaft', '2D drawing'])
    back()
    await waitFor(() => expect(at()).toBe('/cost/pump/5/parts/1'))
    back()
    await waitFor(() => expect(at()).toBe('/cost/pump/5/full/3d'))
    expect(await screen.findByRole('button', { name: 'Show parts' })).toBeInTheDocument()
    back()
    await waitFor(() => expect(at()).toBe('/cost/pump/5/full'))
    back()
    await waitFor(() => expect(at()).toBe('/cost/pump/5'))
  })

  it.each([
    ['/cost/pump/5/full', 'full', '/cost/pump/5'], ['/cost/pump/5/parts', 'parts', '/cost/pump/5'],
    ['/cost/pump/5/full/2d', 'full', '/cost/pump/5/full'], ['/cost/pump/5/full/3d', 'full', '/cost/pump/5/full'],
    ['/cost/pump/5/parts/2', 'part', '/cost/pump/5/parts'], ['/cost/pump/5/parts/2/2d', 'part', '/cost/pump/5/parts/2'],
    ['/cost/pump/5/parts/1/3d', 'part', '/cost/pump/5/parts/1'],
  ])('%s opened directly shows its page; Back goes one step up, in its place in the history', async (address, view, above) => {
    fakeFetch(replies())
    renderAt(address, <App />)
    await waitFor(() => expect(page()).toHaveAttribute('data-pump-page', view))
    await screen.findByRole('link', { name: 'GX pump' })
    const pages = window.history.length
    back()
    expect(at()).toBe(above)
    expect(window.history.length).toBe(pages) // the browser's Back does not come down here again
  })

  it('Full pump is a small page with two choices; 2D and 3D change without filling the history', async () => {
    fakeFetch(replies())
    renderAt('/cost/pump/5', <App />)
    fireEvent.click(await screen.findByRole('link', { name: /^Full pump/ }))
    const two = await screen.findByRole('link', { name: /^2D drawing/ })
    expect(screen.getByRole('link', { name: /^3D model/ })).toHaveAttribute('href', '/cost/pump/5/full/3d')
    await waitFor(() => expect(document.querySelectorAll('[data-view-go] img')).toHaveLength(2))
    expect(document.querySelector('[data-cost-box], [data-part-drawing], [data-pump-model], [data-fold]')).toBeNull()
    fireEvent.click(two)
    expect(await screen.findByAltText('Front view of GX pump')).toBeInTheDocument()
    expect(document.querySelector('[data-pump-model]')).toBeNull()
    const pages = window.history.length
    for (const draw of ['3D model', '2D drawing', '3D model'] as const) fireEvent.click(onDrawing(draw))
    expect(at()).toBe('/cost/pump/5/full/3d')
    expect(onDrawing('3D model')).toHaveAttribute('aria-current', 'page')
    expect(document.querySelector('[data-part-drawing]')).toBeNull()
    expect(await screen.findByRole('button', { name: 'Show parts' })).toBeInTheDocument()
    expect(document.querySelector('[data-cost-box]')).toHaveTextContent('Estimated cost')
    expect(window.history.length).toBe(pages)
    back()
    await waitFor(() => expect(at()).toBe('/cost/pump/5/full'))
  })

  it('a click on the path goes back to that page, and the browser agrees', async () => {
    fakeFetch(replies())
    renderAt('/cost/pump/5', <App />)
    fireEvent.click(await screen.findByRole('link', { name: /^Parts/ }))
    fireEvent.click(within((await screen.findAllByRole('listitem')).find((li) => li.textContent?.includes('Drive shaft'))!).getByRole('link'))
    fireEvent.click(await screen.findByRole('link', { name: /^2D drawing/ }))
    fireEvent.click((await path()).getByRole('link', { name: 'Parts' }))
    await waitFor(() => expect(at()).toBe('/cost/pump/5/parts'))
    act(() => window.history.back())
    await waitFor(() => expect(at()).toBe('/cost/pump/5'))
  })

  it('a path link of a directly opened address is a plain link', async () => {
    fakeFetch(replies())
    renderAt('/cost/pump/5/parts/1/2d', <App />)
    await screen.findByAltText('Front view of Drive shaft')
    fireEvent.click((await path()).getByRole('link', { name: 'Parts' }))
    expect(at()).toBe('/cost/pump/5/parts')
    back()
    await waitFor(() => expect(at()).toBe('/cost/pump/5/parts/1/2d'))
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

  it('shows the full pump\'s views and 3D model with the cost, and keeps the number of pumps made together from page to page', async () => {
    const fetch = fakeFetch(replies({ '/api/cost/pumps/5': (init) => ({ body: init?.method === 'POST' ? { ...PUMP, batch_qty: 40 } : PUMP }) }))
    renderAt('/cost/pump/5/full/2d', <App />)
    for (const name of ['Front', 'Top', 'Side']) expect(await screen.findByAltText(`${name} view of GX pump`)).toBeInTheDocument()
    expect(renderers).toHaveLength(0)
    const field = screen.getByLabelText('Pumps made together')
    fireEvent.change(field, { target: { value: '0' } })
    fireEvent.blur(field)
    expect(screen.getByText('A whole number from 1')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/cost/pumps/5')).toEqual([])
    fireEvent.change(field, { target: { value: '40' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, '/api/cost/pumps/5')).toEqual([{ batch_qty: 40 }]))
    await waitFor(() => expect(tile('Estimated cost for 40 pumps so far')).toBeInTheDocument())
    fireEvent.click(onDrawing('3D model'))
    await waitFor(() => expect(renderers).toHaveLength(1))
    expect(screen.getByLabelText('Pumps made together')).toHaveValue(40)
    expect(screen.queryByRole('list', { name: 'The parts by colour' })).toBeNull() // the names are in the parts list
    expect(document.querySelector('[data-side-by-side]')).toBeNull()
    // the rest is closed under the picture
    expect(screen.queryByRole('list', { name: 'Parts without a cost' })).toBeNull()
    await unfold(/^Cost details/)
    expect(tile('Machining')).toHaveTextContent('INR 120.00')
    expect(tile('Weight')).toHaveTextContent('of 1 of 3 parts')
    expect(document.querySelector('[data-prices-line]')).toHaveTextContent('Prices read on 23-Dec-2026')
    expect(screen.getByRole('list', { name: 'Parts without a cost' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: 'See the price of every part' }))
    expect(at()).toBe('/cost/pump/5/parts')
    expect(await screen.findByLabelText('Pumps made together')).toHaveValue(40)
  })

  it('costs one made part, shows its 3D model in the page and saves a choice at once', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/cost/pump/5/parts/1', <App />)
    expect(await screen.findByText('INR 320.00', { selector: '[data-part-cost-line] b:first-child' })).toBeInTheDocument()
    expect(document.querySelector('[data-cost-box], [data-breakdown]')).toBeNull()
    expect(screen.queryByLabelText(/^Material/)).toBeNull() // closed
    fireEvent.click(screen.getByRole('link', { name: /^3D model/ }))
    await waitFor(() => expect(renderers).toHaveLength(1))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('button', { name: 'Reset view' })).toBeInTheDocument()
    const box = document.querySelector('[data-cost-box]')
    for (const text of ['Estimated cost', 'INR 320.00', 'MaterialINR 200.00', 'MachiningINR 120.00', '10 pumps × 1 per pump = a batch of 10']) expect(box).toHaveTextContent(text)
    await unfold(/^Cost details/)
    expect(tile('Total per part')).toHaveTextContent('INR 320.00')
    expect(screen.getByText('Surface area')).toBeInTheDocument()
    await unfold(/^Change material or price/)
    expect(screen.getByLabelText(/^Material(?! price)/)).toHaveValue('FC200')
    fireEvent.click(screen.getByRole('button', { name: 'Buy' }))
    await waitFor(() => expect(callsTo(fetch, '/api/cost/pumps/5/parts/1')).toEqual([{ make_or_buy: 'buy' }]))
    // 2D and back: the model is not read again
    fireEvent.click(onDrawing('2D drawing'))
    expect(await screen.findByAltText('Front view of Drive shaft')).toBeInTheDocument()
    fireEvent.click(onDrawing('3D model'))
    await waitFor(() => expect(renderers).toHaveLength(2))
    expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/parts/1/mesh'))).toHaveLength(1)
  })

  it('a part without a 3D model says why', async () => {
    fakeFetch(replies({ '/api/cost/pumps/5/parts/1/mesh': { body: { status: 'unavailable', from: null, reason: 'No model was kept.', mesh: null, faces: null } } }))
    renderAt('/cost/pump/5/parts/1/3d', <App />)
    expect(await screen.findByText(/3D model unavailable - no model was kept\. Open the 2D drawing above/)).toBeInTheDocument()
  })

  it('takes a typed price or the market one for a bought part, and shows why a choice was refused', async () => {
    let status = 400
    const fetch = fakeFetch(replies({
      '/api/cost/pumps/5/parts/2': (init) => (init?.method !== 'POST' ? { body: partReply(PUMP, 2) }
        : status === 400 ? { status, body: { detail: 'The unit price is too large.' } } : { body: partReply(WHOLE, 2) }),
    }))
    renderAt('/cost/pump/5/parts/2/2d', <App />) // not costed yet: its choices are open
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
    renderAt('/cost/pump/5/parts/1/2d', <App />)
    await unfold(/^Change material or price/)
    const field = await screen.findByLabelText(/^Material price \(INR\/kg\)/)
    expect(field).toHaveValue(80)
    fireEvent.change(field, { target: { value: '' } })
    fireEvent.blur(field)
    await waitFor(() => expect(field).toHaveValue(80)) // an empty field brings the found price back
    fireEvent.change(field, { target: { value: '120' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    expect(await screen.findAllByText('Your price')).toHaveLength(2) // under the field and in the cost box
    fireEvent.click(screen.getByRole('button', { name: 'Use the estimate, INR 80.00' }))
    await waitFor(() => expect(screen.queryByText('Your price')).toBeNull())
    expect(callsTo(fetch, '/api/cost/pumps/5/parts/1')).toEqual([{ own_rate_inr_kg: null }, { own_rate_inr_kg: 120 }, { own_rate_inr_kg: null }])
    await unfold(/^Cost details/)
    expect(screen.getAllByText('Our rate, to be confirmed').length).toBeGreaterThan(0)
  })

  it('lets the person choose the poles of a motor when no record says them', async () => {
    const motor = { ...WHOLE.parts[1], name: 'Electric motor', pole_choice: true, motor_poles: null, price: { ...MARKET, inr: 52738, notes: ['4-pole assumed'] } }
    const fetch = fakeFetch(replies({ '/api/cost/pumps/5/parts/2': { body: { ...partReply(WHOLE, 2), part: motor } } }))
    renderAt('/cost/pump/5/parts/2', <App />)
    await unfold(/^Change material or price/)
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
    renderAt('/cost/pump/5/parts/1/3d', <App />)
    await unfold(/^Cost details/)
    await unfold(/^Change material or price/)
    await screen.findByLabelText(/^Material(?! price)/)
    expect(document.body.textContent).not.toMatch(DEMO_WORDS)
    act(() => { window.history.pushState(null, '', '/cost/pump/5/full/2d'); window.dispatchEvent(new PopStateEvent('popstate')) })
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

  it.each(['/cost/pump/5/full/2', '/cost/pump/5/parts/2d', '/cost/pump/5/2d', '/cost/pump/5/parts/1/4d'])('%s is no pump page: not found', async (address) => {
    fakeFetch(replies())
    window.history.pushState(null, '', address)
    render(<RouterProvider><App /></RouterProvider>)
    expect(await screen.findAllByText(/not found/i)).not.toHaveLength(0)
  })
})
