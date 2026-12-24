// 23-Dec (owner): the Cost Estimator starts with "Whole pump" (the default) or "Single part"; a file of the other kind
// is said to be so and goes on without being sent again; a bought part (a bearing) shows its price and no operations; an
// unknown part's operations are only suggested until the person says Make or Buy. fetch is a fake.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { CostPartOperation, CostPrice, CostStepReply } from '../costTypes'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import { boughtCost } from './CostBoughtPart'
import { costHelpContext } from './CostPage'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const GEOMETRY = { volume_mm3: 30000, surface_area_mm2: 9000, length_mm: 62, width_mm: 62, height_mm: 16, finished_weight_kg: null, stock_weight_kg: null }
const shape = (key: string, name: string): CostPartOperation =>
  ({ key, name, machine: 'Turning centre', setup_min: null, run_min: null, work_centres: 0, source: 'shape' })
const OPS = [shape('turning', 'Turning'), shape('facing', 'Facing')]
const NONE = { operations: [], sources: [], makes: [] }
const BEARING_ITEM = { code: 'PP-BRG-L', name: 'Ball bearing, large frame', make_or_buy: 'buy' as const, price: 420 }
const priced = (kind: CostPrice['kind'], label: string, inr: number): CostPrice =>
  ({ kind, label, inr, notes: [], name: 'x', read_on: '2026-12-23', sources: [{ title: 'Shop', url: 'https://example.com', price: '', note: '' }] })
const BEARING: CostStepReply = { price: priced('market', 'Market price', 421), geometry: GEOMETRY, warnings: [], matched_product_code: null, item: BEARING_ITEM, make_or_buy: 'buy', operations: NONE, suggested: OPS }
const UNKNOWN: CostStepReply = { geometry: GEOMETRY, warnings: [], matched_product_code: null, item: null, make_or_buy: '', operations: { operations: OPS, sources: ['shape'], makes: [] }, suggested: [] }
const SHAFT: CostStepReply = { ...UNKNOWN, matched_product_code: 'RM0002', item: { code: 'RM0002', name: 'Shaft FC200 type 2', make_or_buy: 'make', price: null }, make_or_buy: 'make',
  operations: { operations: [{ ...OPS[0], source: 'routing', run_min: 6 }, OPS[1]], sources: ['routing', 'shape'], makes: [] } }
const PART = {
  part_id: 1, product_code: 'RM0002', description: 'Shaft FC200 type 2', drawing_no: '', revision: 'A', material_grade: 'FC200', has_step: true,
  geometry: GEOMETRY, route_id: 7, engineering_confirmed: false, simulated: true, missing: [],
}
const PUMP = { id: 5, name: 'GX pump', bodies: 22, parts: 12 }

function replies(step: Replies[string], extra: Replies = {}): Replies {
  return {
    '/api/me': { body: ASHA }, '/api/chats': { body: { chats: [] } },
    '/api/cost/options': { body: { materials: [{ grade: 'FC200', density_g_cm3: 7.2, inr_per_kg: 95, rate_date: null, source: '', simulated: true }], routes: [{ route_id: 7, name: 'Shaft: turning', simulated: true, operations: [] }], model: null, step_reader: true } },
    '/api/cost/parts': { body: { parts: [PART] } }, '/api/cost/history': { body: { estimates: [] } },
    '/api/cost/pumps': { body: { pumps: [{ ...PUMP, id: 4, name: 'Older pump', source: 'assembly', created_at: '2026-12-23T10:00:00' }], kept: 10 } },
    '/api/cost/step': step, ...extra,
  }
}
const at = () => window.location.pathname
const whole = () => screen.findByRole('radio', { name: /Whole pump/ }, { timeout: 4000 })
const single = () => screen.getByRole('radio', { name: /Single part/ })
const choose = (...names: string[]) => fireEvent.change(screen.getByTestId('step-file'), { target: { files: names.map((n) => new File(['ISO-10303-21;'], n)) } })
const sent = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.filter(([url, init]) => url === '/api/cost/step' && init?.method === 'POST')
const operations = () => document.querySelector('[data-part-operations]')
const noMachining = () => {
  expect(operations()).toBeNull()
  expect(document.querySelector('[data-cost-section="breakdown"]')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Estimate' })).toBeNull()
  expect(document.querySelector('[data-ml-tile]')).toBeNull()
}
async function openSingle(step: CostStepReply, name: string) {
  const fetch = fakeFetch(replies({ body: step }))
  renderAt('/cost', <App />)
  await whole()
  fireEvent.click(single())
  choose(name)
  await screen.findByText(`STEP file ${name}`)
  return fetch
}

afterEach(() => vi.useRealTimers())

describe('Cost Estimator: Whole pump or Single part (23-Dec)', () => {
  it('starts with Whole pump and "Your pumps"; the SAP item and the typed geometry are only under Single part', async () => {
    fakeFetch(replies({ body: BEARING }))
    renderAt('/cost', <App />)
    expect(await whole()).toBeChecked()
    expect(screen.getAllByRole('radio').map((r) => (r as HTMLInputElement).value)).toEqual(['pump', 'single'])
    expect(screen.getByRole('button', { name: "Choose the pump's STEP file" })).toBeInTheDocument()
    expect(screen.getByTestId('step-file')).toHaveAttribute('multiple')
    expect(screen.queryByLabelText('For SAP item (optional)')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Type the geometry instead' })).toBeNull()
    expect(await screen.findByRole('link', { name: 'Older pump' })).toHaveAttribute('href', '/cost/pump/4')

    fireEvent.click(single())
    expect(single()).toBeChecked()
    expect(screen.getByLabelText('For SAP item (optional)')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Type the geometry instead' })).toBeInTheDocument()
    expect(screen.getByTestId('step-file')).not.toHaveAttribute('multiple')
    expect(screen.queryByRole('link', { name: 'Older pump' })).toBeNull()
  })

  it('/cost?part=<code> opens Single part with that item', async () => {
    fakeFetch(replies({ body: SHAFT }))
    renderAt('/cost?part=rm0002', <App />)
    await whole()
    expect(single()).toBeChecked()
    expect(screen.getByLabelText('For SAP item (optional)')).toHaveValue('RM0002')
  })

  it('says it is reading, with the time so far', async () => {
    fakeFetch(replies({ body: BEARING }))
    renderAt('/cost', <App />)
    await whole()
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => undefined)))
    choose('pump.step')
    expect(screen.getByText('Reading the pump…')).toBeInTheDocument()
    act(() => { vi.advanceTimersByTime(65_000) })
    expect(screen.getByRole('timer')).toHaveTextContent('1:05')
    expect(screen.getByRole('button', { name: "Choose the pump's STEP file" })).toBeDisabled()
    expect(single()).toBeDisabled()
  })

  it('Whole pump: a file with one body says so and goes on as a single part without being sent again', async () => {
    const fetch = fakeFetch(replies({ body: BEARING }))
    renderAt('/cost', <App />)
    await whole()
    choose('PP-BRG-L_Ball_bearing.step')
    const box = await screen.findByText(/This file has only one part\. Choose the whole pump file, or select all its part files together\./)
    expect(at()).toBe('/cost')
    expect(document.querySelector('[data-subject]')).toBeNull()
    noMachining()
    fireEvent.click(within(box.closest('[data-wrong-kind]') as HTMLElement).getByRole('button', { name: 'Cost it as a single part' }))
    expect(single()).toBeChecked()
    expect(single()).toHaveFocus()
    expect(screen.getByRole('region', { name: /Bought part/ })).toBeInTheDocument()
    expect(sent(fetch)).toHaveLength(1)
  })

  it('Single part: a file with many bodies says it is a whole pump and opens it without being sent again', async () => {
    const fetch = fakeFetch(replies({ body: { pump: PUMP } }))
    renderAt('/cost', <App />)
    await whole()
    fireEvent.click(single())
    choose('GX_pump.step')
    expect(await screen.findByText('This file is a whole pump: 22 pieces, 12 different parts.')).toBeInTheDocument()
    expect(at()).toBe('/cost')
    expect(document.querySelector('[data-subject]')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Open as a whole pump' }))
    await waitFor(() => expect(at()).toBe('/cost/pump/5'))
    expect(sent(fetch)).toHaveLength(1)
  })

  it('a bearing is a bought part: its market price x quantity, no operations, machining or ML estimate', async () => {
    await openSingle(BEARING, 'PP-BRG-L_Ball_bearing.step')
    const box = screen.getByRole('region', { name: /Bought part/ })
    expect(document.querySelector('[data-subject-item]')).toHaveTextContent('Item PP-BRG-L · Ball bearing, large frame')
    expect(screen.getByRole('button', { name: 'Buy' })).toHaveAttribute('aria-pressed', 'true')
    noMachining()
    expect(within(box).getByLabelText('Unit price (INR)')).toHaveValue(421)
    expect(within(box).getByRole('button', { name: /^Market price/ })).toBeInTheDocument()
    fireEvent.change(within(box).getByLabelText('Quantity'), { target: { value: '3' } })
    expect(box).toHaveTextContent('INR 1,263.00')
    fireEvent.change(within(box).getByLabelText('Unit price (INR)'), { target: { value: '' } })
    expect(box).toHaveTextContent('type the unit price')
    fireEvent.change(within(box).getByLabelText('Unit price (INR)'), { target: { value: '400' } })
    expect(box).toHaveTextContent('Your price')
    fireEvent.click(within(box).getByRole('button', { name: 'Use the market price, INR 421.00' }))
    expect(box).toHaveTextContent('INR 1,263.00')

    // the person may still make it: then its shape's operations, marked as suggested
    fireEvent.click(screen.getByRole('button', { name: 'Make' }))
    expect(operations()).toHaveTextContent('Suggested from the shape')
    expect(screen.queryByRole('region', { name: /Bought part/ })).toBeNull()
  })

  it('an unknown part: suggested operations and no silent Make or Buy; Buy takes them away', async () => {
    await openSingle(UNKNOWN, 'bracket.step')
    for (const name of ['Make', 'Buy']) expect(screen.getByRole('button', { name })).toHaveAttribute('aria-pressed', 'false')
    expect(document.querySelector('[data-make-or-buy-hint]')).toHaveTextContent('choose whether you make or buy it')
    expect(operations()).toHaveTextContent('Suggested from the shape')
    fireEvent.click(screen.getByRole('button', { name: 'Buy' }))
    noMachining()
    expect(screen.getByRole('region', { name: /Bought part/ })).toHaveTextContent('No price is known: type yours')
  })

  it('a motor whose poles are not recorded: 4-pole assumed, the person may choose 2-pole', async () => {
    const [two, four] = [{ ...priced('market', 'Market price', 49705), notes: ['2-pole, as chosen'] }, { ...priced('market', 'Market price', 52738), notes: ['4-pole, as chosen'] }]
    await openSingle({ ...BEARING, item: { ...BEARING_ITEM, name: 'Electric motor 7.5 kW' }, price: { ...four, notes: ['4-pole assumed'] }, pole_prices: { 2: two, 4: four } }, 'motor.step')
    const box = screen.getByRole('region', { name: /Bought part/ })
    expect(box).toHaveTextContent('4-pole assumed')
    fireEvent.click(within(box).getByRole('button', { name: '2-pole' }))
    expect(within(box).getByLabelText('Unit price (INR)')).toHaveValue(49705)
    expect(box).toHaveTextContent('2-pole, as chosen')
  })

  it('a made part keeps its recorded operations and the estimate', async () => {
    await openSingle(SHAFT, 'RM0002_Drive_shaft.step')
    expect(screen.getByRole('button', { name: 'Make' })).toHaveAttribute('aria-pressed', 'true')
    expect(operations()).not.toHaveTextContent('Suggested from the shape')
    expect(screen.getByRole('button', { name: 'Estimate' })).toBeInTheDocument()
  })

  it('works out the bought total to the paise and tells the page assistant only the price', () => {
    expect(boughtCost({ price: '12.35', quantity: '3' })).toEqual({ unit: 12.35, quantity: 3, total: 37.05 })
    expect(boughtCost({ price: '-1', quantity: '2.5' })).toEqual({ unit: null, quantity: null, total: null })
    const subject = { kind: 'step' as const, geometry: GEOMETRY, fileName: 'b.step', productCode: '', warnings: [], item: BEARING_ITEM, suggested: OPS }
    const data = { options: { materials: [], routes: [], model: null, step_reader: true }, parts: [] }
    const context = costHelpContext(data, subject, { material: '', stockKg: null }, null, null, { price: '420', quantity: '2' })
    expect(context.selection).toMatchObject({ part: 'PP-BRG-L · Ball bearing, large frame', make_or_buy: 'buy', total_inr: 840 })
    expect((context.summary ?? []).join(' ')).not.toMatch(/Operations of the chosen part/)
  })
})
