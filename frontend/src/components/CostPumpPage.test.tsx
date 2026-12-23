// 23-Dec: a whole pump on the Cost Estimator: several files (or one file with many bodies) open the pump's page; its two
// buttons "Full pump" and "Parts"; every page has its own address (a refresh opens it again), a Back button and a path;
// the total says when it is not complete; one part's choices; "Your pumps"; what the page assistant is told.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { CostMeshReply, CostPump, CostPumpModel, CostPumpPart, CostPumpPartReply } from '../costTypes'
import { RouterProvider } from '../router'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import { renderers, resetThree } from '../test/fakeThree'
import { pumpHelpContext } from './CostPumpPage'
import { partColour, pumpMesh } from './costPumpShared'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('three', async (importOriginal) => ({
  ...(await importOriginal<typeof import('three')>()), WebGLRenderer: (await import('../test/fakeThree')).FakeWebGLRenderer,
}))
vi.mock('three/examples/jsm/controls/OrbitControls.js', () => import('../test/fakeThree'))

const DEMO_WORDS = /\b(demo|simulated|simulation|synthetic|sample|generated|real data)\b/i
const SVG = '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0,0 L10,10"/></svg>'
const VIEWS = (['front', 'top', 'side', 'iso'] as const).map((key) => ({ key, label: { front: 'Front', top: 'Top', side: 'Side', iso: '3D' }[key], svg: SVG }))
const DRAWING = { status: 'ok' as const, from: 'step' as const, reason: '', views: VIEWS }
const GEOMETRY = { volume_mm3: 200000, surface_area_mm2: 9000, length_mm: 180, width_mm: 32, height_mm: 32, finished_weight_kg: 1.4, stock_weight_kg: 2 }

const part = (over: Partial<CostPumpPart>): CostPumpPart => ({
  seq: 1, name: 'Drive shaft', file: '', quantity: 1, item: { code: 'RM0002', name: 'Shaft FC200 type 2' }, make_or_buy: 'make',
  material_grade: 'FC200', route_id: 7, own_material: 'FC200', own_route_id: 7, stock_weight_kg: null, unit_price: null,
  recorded_price: null, unit_weight_kg: null, geometry: GEOMETRY, weight_kg: 1.4, batch: 10, unit_cost: 320, line_cost: 320, needs: [], ...over,
})
const SHAFT = part({})
const BEARING = part({
  seq: 2, name: 'Ball bearing', quantity: 2, item: { code: 'PP-BRG-L', name: 'Ball bearing, large frame' }, make_or_buy: 'buy', material_grade: '',
  route_id: null, own_material: '', own_route_id: null, recorded_price: 420, weight_kg: null, batch: 20, unit_cost: null, line_cost: null, needs: ['unit price'],
})
const COVER = part({
  seq: 3, name: 'Part 3', quantity: 1, item: null, make_or_buy: '', material_grade: '', route_id: null, own_material: '', own_route_id: null,
  weight_kg: null, unit_cost: null, line_cost: null, needs: ['Make or Buy'],
})
const PUMP: CostPump = {
  id: 5, name: 'GX pump', created_at: '2026-12-23T10:00:00', source: 'assembly', files: ['GX_pump.step'], bodies: 4, size_mm: [548, 240, 254],
  batch_qty: 10, warnings: [], parts: [SHAFT, BEARING, COVER],
  items: [{ code: 'PP-BRG-L', name: 'Ball bearing, large frame', make_or_buy: 'buy', price: 420 }, { code: 'RM0002', name: 'Shaft FC200 type 2', make_or_buy: 'make', price: null }],
  totals: {
    parts: 3, costed: 1, complete: false, per_pump: 320, batch_total: 3200, material: 200, machining: 120, bought: 0,
    missing: [{ seq: 2, name: 'Ball bearing', needs: ['unit price'] }, { seq: 3, name: 'Part 3', needs: ['Make or Buy'] }],
    weight_kg: 1.4, weight_known: 1, recorded_prices: 1,
  },
}
const WHOLE: CostPump = {
  ...PUMP, parts: [SHAFT, { ...BEARING, unit_price: 420, unit_cost: 420, line_cost: 840, needs: [] }, { ...COVER, make_or_buy: 'buy', unit_price: 40, unit_cost: 40, line_cost: 40, needs: [] }],
  totals: { ...PUMP.totals, costed: 3, complete: true, per_pump: 1200, batch_total: 12000, bought: 880, missing: [], recorded_prices: 0 },
}
const MODEL: CostPumpModel = {
  status: 'ok', reason: '', meshes: [{ vertices: [0, 0, 0, 10, 0, 0, 0, 10, 0], indices: [0, 1, 2] }],
  placements: [{ part: 1, mesh: 0, matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0] }, { part: 2, mesh: 0, matrix: [0, -1, 0, 100, 1, 0, 0, 0, 0, 0, 1, 5] }],
}
const MESH: CostMeshReply = {
  status: 'ok', from: 'step', reason: '', faces: { total: 5, planar: 3, cylindrical: 2, other: 0 },
  mesh: { vertices: [0, 0, 0, 10, 0, 0, 0, 10, 0], indices: [0, 1, 2], triangles: 1, bbox: { min: [0, 0, 0], max: [10, 10, 1], size: [10, 10, 1] } },
}
const OPTIONS = {
  materials: [{ grade: 'FC200', density_g_cm3: 7.2, inr_per_kg: 95, rate_date: null, source: '', simulated: true, description: 'Grey cast iron' }],
  routes: [{ route_id: 7, name: 'Shaft: turning', simulated: true, operations: [] }], model: null, step_reader: true,
}
const ESTIMATE = {
  ok: true, missing: [], inputs: {}, material: { grade: 'FC200', weight_kg: 2, weight_from: 'stock weight', inr_per_kg: 100, cost_per_part: 200 },
  operations: [{ seq: 10, operation: 'Turning', work_centre: '', setup_min_per_batch: 60, run_min_per_part: 6, hourly_rate_inr: 600, setup_share_per_part: 60, cost_per_part: 120 }],
  machining_per_part: 120, total_per_part: 320, batch_qty: 10, batch_total: 3200, model: null, assumptions: [], simulated: true,
}
const partReply = (pump: CostPump, seq: number): CostPumpPartReply => ({
  pump, part: pump.parts[seq - 1], estimate: pump.parts[seq - 1].make_or_buy === 'make' ? ESTIMATE : null, operations: [], drawing: DRAWING,
})

function replies(extra: Replies = {}): Replies {
  return {
    '/api/me': { body: ASHA }, '/api/chats': { body: { chats: [] } },
    '/api/cost/options': { body: OPTIONS }, '/api/cost/parts': { body: { parts: [] } }, '/api/cost/history': { body: { estimates: [] } },
    '/api/cost/pumps': { body: { pumps: [], kept: 10 } },
    '/api/cost/pumps/5': { body: PUMP }, '/api/cost/pumps/5/drawing': { body: DRAWING }, '/api/cost/pumps/5/model': { body: MODEL },
    '/api/cost/pumps/5/pictures': { body: { pictures: { 1: SVG, 2: SVG } } },
    '/api/cost/pumps/5/parts/1': { body: partReply(PUMP, 1) }, '/api/cost/pumps/5/parts/2': { body: partReply(PUMP, 2) },
    '/api/cost/pumps/5/parts/1/mesh': { body: MESH }, ...extra,
  }
}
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
    expect(tile('Cost per pump so far')).toHaveTextContent('INR 320.00')
    expect(tile('Cost per pump so far')).toHaveTextContent('not complete: 1 of 3 parts costed')
    const missing = screen.getByRole('list', { name: 'Parts without a cost' })
    expect(within(missing).getByRole('link', { name: 'Ball bearing' })).toHaveAttribute('href', '/cost/pump/5/parts/2')
    fireEvent.click(screen.getByRole('button', { name: /Use the recorded price for 1 bought part/ }))
    await waitFor(() => expect(tile('Cost per pump')).toHaveTextContent('INR 1,200.00'))
    expect(tile('Cost per pump')).toHaveTextContent('made INR 320.00 · bought INR 880.00')
    expect(tile('Cost for 10 pumps')).toHaveTextContent('INR 12,000.00')
    expect(screen.queryByText(/not complete/)).toBeNull()
  })

  it('shows the full pump with its views, a colour per part and the number of pumps made together', async () => {
    const fetch = fakeFetch(replies({ '/api/cost/pumps/5': (init) => ({ body: init?.method === 'POST' ? { ...PUMP, batch_qty: 40 } : PUMP }) }))
    renderAt('/cost/pump/5/full', <App />)
    for (const name of ['Front', 'Top', 'Side']) expect(await screen.findByAltText(`${name} view of GX pump`)).toBeInTheDocument()
    await waitFor(() => expect(renderers).toHaveLength(1))
    expect(within(screen.getByRole('list', { name: 'The parts by colour' })).getAllByRole('link')).toHaveLength(3)
    expect(document.querySelector('[data-side-by-side]')).toBeNull()
    const field = screen.getByLabelText('Pumps made together')
    fireEvent.change(field, { target: { value: '0' } })
    fireEvent.blur(field)
    expect(screen.getByText('A whole number from 1')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/cost/pumps/5')).toEqual([])
    fireEvent.change(field, { target: { value: '40' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, '/api/cost/pumps/5')).toEqual([{ batch_qty: 40 }]))
    await waitFor(() => expect(tile('Cost for 40 pumps so far')).toBeInTheDocument())
  })

  it('costs one made part, opens its 3D model and saves a choice at once', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/cost/pump/5/parts/1', <App />)
    expect(await screen.findByLabelText(/^Material/)).toHaveValue('FC200')
    expect(tile('Total per part')).toHaveTextContent('INR 320.00')
    expect(screen.getByText('10 pumps × 1 per pump = a batch of 10')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'View in 3D' }))
    expect(await screen.findByRole('dialog', { name: /Drive shaft/ })).toBeInTheDocument()
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(screen.getByRole('button', { name: 'Buy' }))
    await waitFor(() => expect(callsTo(fetch, '/api/cost/pumps/5/parts/1')).toEqual([{ make_or_buy: 'buy' }]))
  })

  it('takes a typed price or the recorded one for a bought part, and shows why a choice was refused', async () => {
    let status = 400
    const fetch = fakeFetch(replies({
      '/api/cost/pumps/5/parts/2': (init) => (init?.method !== 'POST' ? { body: partReply(PUMP, 2) }
        : status === 400 ? { status, body: { detail: 'The unit price is too large.' } } : { body: partReply(WHOLE, 2) }),
    }))
    renderAt('/cost/pump/5/parts/2', <App />)
    const price = await screen.findByLabelText('Price per piece (INR)')
    expect(screen.getByRole('alert')).toHaveTextContent('unit price')
    fireEvent.change(price, { target: { value: '9e99' } })
    fireEvent.blur(price)
    expect(await screen.findByText('The unit price is too large.')).toBeInTheDocument()
    status = 200
    fireEvent.click(screen.getByRole('button', { name: /Use the recorded price, INR 420.00/ }))
    await waitFor(() => expect(tile('In one pump')).toHaveTextContent('INR 840.00'))
    expect(callsTo(fetch, '/api/cost/pumps/5/parts/2').at(-1)).toEqual({ unit_price: 420 })
    expect(price).toHaveValue(420)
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
    await screen.findByLabelText(/^Material/)
    expect(document.body.textContent).not.toMatch(DEMO_WORDS)
    act(() => { window.history.pushState(null, '', '/cost/pump/5/full'); window.dispatchEvent(new PopStateEvent('popstate')) })
    await screen.findByAltText('Front view of GX pump')
    expect(document.body.textContent).not.toMatch(DEMO_WORDS)
  })
})

describe('the pump\'s pieces', () => {
  it('puts every body at its place with its part\'s colour', () => {
    const { mesh, runs } = pumpMesh(MODEL)!
    expect(mesh.triangles).toBe(2)
    expect(mesh.vertices.slice(9)).toEqual([100, 0, 5, 100, 10, 5, 90, 0, 5]) // a quarter turn, then moved
    expect(mesh.indices).toEqual([0, 1, 2, 3, 4, 5])
    expect(mesh.bbox).toEqual({ min: [0, 0, 0], max: [100, 10, 5], size: [100, 10, 5] })
    expect(runs).toEqual([{ start: 0, count: 3, colour: partColour(1) }, { start: 3, count: 3, colour: partColour(2) }])
    expect(pumpMesh({ ...MODEL, placements: [] })).toBeNull()
  })

  it('tells the page assistant the total, what is missing and the parts', () => {
    const text = (pumpHelpContext(PUMP, 'parts', null).summary ?? []).join('\n')
    expect(text).toContain('Cost of one pump: INR 320.00 - not complete, 1 of 3 parts costed')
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
