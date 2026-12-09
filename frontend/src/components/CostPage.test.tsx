// 09-Dec: the Cost Estimator (/cost, every user): the simulated-data banner, the parts as cards, a STEP upload (the
// geometry read from it; a 503 = the STEP reader is off -> typed geometry), the estimate's breakdown (the plan's worked
// example: 0.8 kg x INR 120 = 96; one operation, 60 min setup + 10 min run at INR 600/h, batch 20 -> 130; total 226,
// batch 4,520), the missing-inputs message, the what-if at 20 vs 100 parts (226 vs 202), the recent estimates, the
// menu item and the page's title. fetch is a fake (no server); the fake estimate applies the plan's costing rule.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'
import type { CostEstimate, CostEstimateRequest, CostHistoryReply, CostOptions, CostPart } from '../costTypes'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import CostPage from './CostPage'
import { money } from './costShared'

const SHAFT: CostPart = {
  part_id: 1, product_code: 'FG01484', description: 'Pump shaft 25 mm', drawing_no: 'DRG-1484', revision: 'B',
  material_grade: 'EN8', has_step: true,
  geometry: { volume_mm3: 101910, surface_area_mm2: 24500, length_mm: 180, width_mm: 30, height_mm: 30, finished_weight_kg: 0.62, stock_weight_kg: 0.8 },
  route_id: 7, engineering_confirmed: true, simulated: true, missing: [],
}
const BUSH: CostPart = {
  part_id: 2, product_code: 'FG01500', description: 'Bearing bush', drawing_no: 'DRG-1500', revision: 'A',
  material_grade: 'EN8', has_step: false, geometry: null, route_id: null, engineering_confirmed: false, simulated: true,
  missing: ['approved drawing', 'route'],
}

const OPTIONS: CostOptions = {
  materials: [
    { grade: 'EN8', density_g_cm3: 7.85, inr_per_kg: 120, rate_date: '2026-12-01', source: 'Demo rate', simulated: true },
    { grade: 'SS304', density_g_cm3: 8, inr_per_kg: 260, rate_date: '2026-12-01', source: 'Demo rate', simulated: true },
  ],
  routes: [{
    route_id: 7, name: 'Shaft turning', simulated: true,
    operations: [{ seq: 10, operation: 'CNC turning', work_centre: 'CNC-01', setup_min_per_batch: 60, run_min_per_part: 10, hourly_rate_inr: 600 }],
  }],
  model: { trained_at: '2026-12-08T17:30:00', cases: 240, test_designs: 2, mae_inr_per_part: 6.5, note: 'Labels come from the costing rule.' },
  step_reader: true,
}

const HISTORY: CostHistoryReply = {
  estimates: [{ id: 5, created_at: '2026-12-09T10:15:00', product_code: 'FG01484', material_grade: 'EN8', batch_qty: 20, total_per_part: 226, batch_total: 4520 }],
}

/** The plan's costing rule, as the server applies it: 0.8 kg x INR/kg; (60 min / batch + 10 min) / 60 x INR 600. */
function ruleEstimate(body: CostEstimateRequest): CostEstimate {
  const rate = OPTIONS.materials.find((m) => m.grade === body.material_grade)!.inr_per_kg
  const kg = body.stock_weight_kg ?? 0.8
  const n = body.batch_qty
  const material = kg * rate
  const setup = (60 / n / 60) * 600
  const op = setup + (10 / 60) * 600
  const total = material + op
  return {
    ok: true, missing: [], inputs: { ...body },
    material: { grade: body.material_grade, weight_kg: kg, weight_from: 'raw stock weight', inr_per_kg: rate, cost_per_part: material },
    operations: [{ seq: 10, operation: 'CNC turning', work_centre: 'CNC-01', setup_min_per_batch: 60, run_min_per_part: 10, hourly_rate_inr: 600, setup_share_per_part: setup, cost_per_part: op }],
    machining_per_part: op, total_per_part: total, batch_qty: n, batch_total: total * n,
    model: { machining_per_part: 128, mae_inr_per_part: 6.5, note: 'Trained on 240 simulated cases.' },
    assumptions: ['Rates and times are simulated.', 'Setup time is shared over the batch.'],
    simulated: true,
  }
}

function replies(extra: Replies = {}): Replies {
  return {
    '/api/cost/options': { body: OPTIONS },
    '/api/cost/parts': { body: { parts: [SHAFT, BUSH] } },
    '/api/cost/history': { body: HISTORY },
    '/api/cost/estimate': (init) => ({ body: ruleEstimate(JSON.parse(String(init?.body))) }),
    ...extra,
  }
}

const section = (name: RegExp | string) => screen.getByRole('region', { name })
const geometryBox = () => document.querySelector('dl[aria-label="Geometry"]') as HTMLElement
const tile = (label: string) => document.querySelector(`[data-tile="${label}"]`) as HTMLElement

async function openPage(extra: Replies = {}) {
  const fetch = fakeFetch(replies(extra))
  renderAt('/cost', <CostPage />)
  await screen.findByRole('list', { name: 'Parts' })
  return fetch
}

async function estimateShaft() {
  fireEvent.click(screen.getByRole('button', { name: /FG01484/ }))
  fireEvent.click(await screen.findByRole('button', { name: 'Estimate' }))
  await screen.findByText('Machining per part', { selector: 'td' })
}

describe('Cost Estimator (09-Dec)', () => {
  it('formats money in INR with Indian grouping', () => {
    expect(money(4520)).toBe('INR 4,520')
    expect(money(226)).toBe('INR 226')
    expect(money(1234567.891)).toBe('INR 12,34,567.89')
    expect(money(null)).toBe('-')
  })

  it('shows the banner: what is simulated, and that the costing rule can be adapted', async () => {
    await openPage()
    const banner = screen.getByRole('note', { name: 'About this page' })
    expect(banner).toHaveTextContent('Simulated data: the material rates, the routes and their times and the demo parts are made up for this demo')
    expect(banner).toHaveTextContent('proof of concept of estimating manufacturing cost from a STEP file')
    expect(banner).toHaveTextContent("adapted to the company's own")
  })

  it('names nothing as simulated when nothing is', async () => {
    fakeFetch(replies({
      '/api/cost/options': { body: { ...OPTIONS, materials: OPTIONS.materials.map((m) => ({ ...m, simulated: false })), routes: OPTIONS.routes.map((r) => ({ ...r, simulated: false })) } },
      '/api/cost/parts': { body: { parts: [{ ...SHAFT, simulated: false }] } },
    }))
    renderAt('/cost', <CostPage />)
    await screen.findByRole('list', { name: 'Parts' })
    expect(document.querySelector('[data-cost-simulated]')).toBeNull()
    expect(screen.getByRole('note', { name: 'About this page' })).toHaveTextContent('proof of concept')
  })

  it('lists the parts as cards with their drawing, material, badges and missing inputs, and filters them', async () => {
    await openPage()
    const list = screen.getByRole('list', { name: 'Parts' })
    const shaft = within(list).getByRole('button', { name: /FG01484/ })
    expect(shaft).toHaveTextContent('Pump shaft 25 mm')
    expect(shaft).toHaveTextContent('Drawing DRG-1484 rev B · EN8')
    expect(shaft).toHaveTextContent('STEP file')
    expect(shaft).toHaveTextContent('Engineering confirmed')
    expect(shaft).toHaveTextContent('Simulated')
    const bush = within(list).getByRole('button', { name: /FG01500/ })
    expect(bush).toHaveTextContent('no STEP')
    expect(bush).not.toHaveTextContent('Engineering confirmed')
    expect(bush).toHaveTextContent('Missing: approved drawing, route')

    fireEvent.change(screen.getByRole('searchbox', { name: 'Find a part' }), { target: { value: 'bush' } })
    expect(within(list).queryByRole('button', { name: /FG01484/ })).toBeNull()
    expect(within(list).getByRole('button', { name: /FG01500/ })).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Find a part' }), { target: { value: 'gearbox' } })
    expect(screen.getByText('No part matches "gearbox".')).toBeInTheDocument()

    // the model's line next to the section title
    expect(document.querySelector('[data-cost-model]')).toHaveTextContent('240 cases, 2 held-out designs · MAE INR 6.5 per part')
  })

  it('shows the chosen part with its geometry, and its route and material already chosen', async () => {
    await openPage()
    fireEvent.click(screen.getByRole('button', { name: /FG01484/ }))
    expect(screen.getByRole('button', { name: /FG01484/ })).toHaveAttribute('aria-pressed', 'true')
    const geometry = geometryBox()
    expect(geometry).toHaveTextContent('1,01,910 mm³')
    expect(geometry).toHaveTextContent('24,500 mm²')
    expect(geometry).toHaveTextContent('180 × 30 × 30 mm')
    expect(geometry).toHaveTextContent('0.8 kg')
    expect(screen.getByLabelText('Material')).toHaveValue('EN8')
    expect(screen.getByLabelText('Route')).toHaveValue('7')
    expect(screen.getByLabelText('Batch size (parts)')).toHaveValue(20)
    expect(screen.getByLabelText('Raw stock weight per part (kg, optional)')).toHaveValue(0.8)
    // the route's operations under it
    const ops = screen.getByRole('table', { name: 'Operations of Shaft turning' })
    expect(ops).toHaveTextContent('CNC turning')
    expect(ops).toHaveTextContent('INR 600')
  })

  it('estimates the plan\'s worked example: 96 + 130 = INR 226 per part, INR 4,520 for 20 parts', async () => {
    const fetch = await openPage()
    await estimateShaft()
    expect(callsTo(fetch, '/api/cost/estimate')).toEqual([
      { part_id: 1, route_id: 7, stock_weight_kg: 0.8, material_grade: 'EN8', batch_qty: 20 },
    ])
    expect(tile('Material per part')).toHaveTextContent('INR 96')
    expect(tile('Machining per part')).toHaveTextContent('INR 130')
    expect(tile('Total per part')).toHaveTextContent('INR 226')
    expect(tile('Total for the batch')).toHaveTextContent('INR 4,520')
    expect(tile('Total for the batch')).toHaveTextContent('20 parts')
    expect(document.querySelector('[data-material-line]')).toHaveTextContent('0.8 kg (raw stock weight) × INR 120/kg = INR 96 per part')
    const row = document.querySelector('[data-operation="10"]') as HTMLElement
    const cells = within(row).getAllByRole('cell').map((c) => c.textContent)
    expect(cells).toEqual(['10', 'CNC turningCNC-01', '60', 'INR 30', '10', 'INR 600', 'INR 130'])
    expect(document.querySelector('[data-model-line]')).toHaveTextContent(
      'Model prediction for machining: INR 128 per part, next to INR 130 by the costing rule · mean absolute error INR 6.5 per part')
    expect(document.querySelector('[data-model-line]')).toHaveTextContent('Trained on 240 simulated cases.')
    expect(within(screen.getByRole('list', { name: 'Assumptions' })).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['Rates and times are simulated.', 'Setup time is shared over the batch.'])
    expect(screen.getByText('Simulated rates and times')).toBeInTheDocument()
    // the recent estimates are read again after an estimate
    expect(callsTo(fetch, '/api/cost/history', 'GET')).toHaveLength(2)
  })

  it('says what is missing when the server cannot estimate (ok false), and asks for a route first', async () => {
    const fetch = await openPage({
      '/api/cost/estimate': { body: { ...ruleEstimate({ material_grade: 'EN8', route_id: 7, batch_qty: 20 }), ok: false, missing: ['approved drawing', 'geometry'], material: null, operations: [], total_per_part: null, batch_total: null, machining_per_part: null, model: null } },
    })
    fireEvent.click(screen.getByRole('button', { name: /FG01500/ }))
    // the part's own missing inputs, before estimating
    expect(screen.getByText('FG01500 still misses some costing inputs')).toBeInTheDocument()
    expect(screen.getByLabelText('Route')).toHaveValue('')
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    expect(screen.getByText('Before estimating, choose')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/cost/estimate')).toEqual([])

    fireEvent.change(screen.getByLabelText('Route'), { target: { value: '7' } })
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    const box = await screen.findByText('An estimate needs more inputs')
    const missing = within(box.closest('[data-cost-missing]') as HTMLElement).getByRole('list', { name: 'Missing inputs' })
    expect(within(missing).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['approved drawing', 'geometry'])
    expect(document.querySelector('[data-breakdown]')).toBeNull()
    expect(screen.queryByRole('region', { name: /What-if/ })).toBeNull()
    expect(callsTo(fetch, '/api/cost/estimate')).toEqual([{ part_id: 2, route_id: 7, material_grade: 'EN8', batch_qty: 20 }])
  })

  it('compares 20 and 100 parts side by side (INR 226 vs INR 202 per part), and a second material', async () => {
    const fetch = await openPage()
    await estimateShaft()
    const whatIf = section(/What-if comparison/)
    expect(within(whatIf).getByLabelText('Batch size 1')).toHaveValue(20)
    expect(within(whatIf).getByLabelText('Batch size 2')).toHaveValue(100)
    fireEvent.click(within(whatIf).getByRole('button', { name: 'Compare' }))
    const table = await within(whatIf).findByRole('table', { name: 'What-if comparison' })
    const rows = within(table).getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell').map((c) => c.textContent))
    expect(rows).toEqual([
      ['EN8', '20', 'INR 96', 'INR 130', 'INR 226', '-', 'INR 4,520'],
      ['EN8', '100', 'INR 96', 'INR 106', 'INR 202', '−INR 24', 'INR 20,200'],
    ])
    const bars = within(whatIf).getByRole('list', { name: 'Total per part by case' })
    expect(within(bars).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['EN8 · 20 partsINR 226', 'EN8 · 100 partsINR 202'])
    expect(callsTo(fetch, '/api/cost/estimate').slice(1).map((b) => [b.material_grade, b.batch_qty])).toEqual([['EN8', 20], ['EN8', 100]])

    // a second material and a custom batch size
    fireEvent.change(within(whatIf).getByLabelText('Batch size 3 (optional)'), { target: { value: '50' } })
    fireEvent.change(within(whatIf).getByLabelText('Second material (optional)'), { target: { value: 'SS304' } })
    fireEvent.click(within(whatIf).getByRole('button', { name: 'Compare' }))
    await waitFor(() => expect(within(table).getAllByRole('row')).toHaveLength(7))
    expect(callsTo(fetch, '/api/cost/estimate').slice(3).map((b) => [b.material_grade, b.batch_qty])).toEqual([
      ['EN8', 20], ['EN8', 100], ['EN8', 50], ['SS304', 20], ['SS304', 100], ['SS304', 50],
    ])
    expect(document.querySelector('[data-case="SS304-20"]')).toHaveTextContent('INR 208') // 0.8 x 260
    expect(document.querySelector('[data-case="SS304-20"]')).toHaveTextContent('INR 338')
  })

  it('refuses a what-if batch size that is not a whole number', async () => {
    await openPage()
    await estimateShaft()
    const whatIf = section(/What-if comparison/)
    fireEvent.change(within(whatIf).getByLabelText('Batch size 2'), { target: { value: '2.5' } })
    fireEvent.click(within(whatIf).getByRole('button', { name: 'Compare' }))
    expect(within(whatIf).getByRole('alert')).toHaveTextContent('A batch size must be a whole number of parts above 0.')
  })

  it('reads a STEP file for a chosen SAP item and shows its geometry', async () => {
    const fetch = await openPage({
      '/api/cost/step': {
        body: { geometry: { volume_mm3: 88000, surface_area_mm2: 21000, length_mm: 160, width_mm: 28, height_mm: 28, finished_weight_kg: 0.69, stock_weight_kg: null }, warnings: ['Units read as mm.'] },
      },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Upload a STEP file' }))
    fireEvent.change(screen.getByLabelText('For SAP item (optional)'), { target: { value: 'FG01484' } })
    const file = new File(['ISO-10303-21;'], 'shaft-rev-c.step', { type: 'application/step' })
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [file] } })
    expect(await screen.findByText('STEP file shaft-rev-c.step')).toBeInTheDocument()
    const sent = fetch.mock.calls.find(([url]) => url === '/api/cost/step')![1]!
    expect(sent.method).toBe('POST')
    expect((sent.headers as Record<string, string>)['Content-Type']).toBeUndefined() // the browser sets the multipart boundary
    expect((sent.body as FormData).get('product_code')).toBe('FG01484')
    expect(((sent.body as FormData).get('file') as File).name).toBe('shaft-rev-c.step')
    const geometry = geometryBox()
    expect(geometry).toHaveTextContent('88,000 mm³')
    expect(geometry).toHaveTextContent('160 × 28 × 28 mm')
    expect(screen.getByRole('list', { name: 'STEP warnings' })).toHaveTextContent('Units read as mm.')
    // the SAP item's material and route are taken over; the estimate sends the geometry and the SAP code
    expect(screen.getByLabelText('Material')).toHaveValue('EN8')
    fireEvent.change(screen.getByLabelText('Raw stock weight per part (kg, optional)'), { target: { value: '0.8' } })
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    await screen.findByText('Machining per part', { selector: 'td' })
    expect(callsTo(fetch, '/api/cost/estimate')[0]).toEqual({
      geometry: { volume_mm3: 88000, surface_area_mm2: 21000, length_mm: 160, width_mm: 28, height_mm: 28, finished_weight_kg: 0.69, stock_weight_kg: null },
      product_code: 'FG01484', route_id: 7, stock_weight_kg: 0.8, material_grade: 'EN8', batch_qty: 20,
    })
    expect(tile('Total per part')).toHaveTextContent('INR 226')
  })

  it('refuses a file that is not a STEP file before sending it', async () => {
    const fetch = await openPage()
    fireEvent.click(screen.getByRole('button', { name: 'Upload a STEP file' }))
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['x'], 'drawing.pdf')] } })
    expect(screen.getByRole('alert')).toHaveTextContent('Choose a STEP file (.step or .stp).')
    expect(fetch.mock.calls.some(([url]) => url === '/api/cost/step')).toBe(false)
  })

  it('offers typed geometry when the STEP reader answers 503, and estimates from it', async () => {
    const fetch = await openPage({ '/api/cost/step': { status: 503, body: { detail: 'The STEP reader is not running.' } } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload a STEP file' }))
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], 'new.stp')] } })
    expect(await screen.findByText(/The STEP reader is not running right now/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Choose a STEP file' })).toBeNull()
    const form = screen.getByRole('form', { name: 'Typed geometry' })
    fireEvent.change(within(form).getByLabelText('Volume (mm³)'), { target: { value: '101910' } })
    fireEvent.change(within(form).getByLabelText('Raw stock weight (kg)'), { target: { value: '0.8' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Use this geometry' }))
    expect(screen.getByText('Typed geometry')).toBeInTheDocument()
    expect(geometryBox()).toHaveTextContent('1,01,910 mm³')
    // a new design: the material and the route are chosen by hand
    fireEvent.change(screen.getByLabelText('Material'), { target: { value: 'EN8' } })
    fireEvent.change(screen.getByLabelText('Route'), { target: { value: '7' } })
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    await screen.findByText('Machining per part', { selector: 'td' })
    const body = callsTo(fetch, '/api/cost/estimate')[0]
    expect(body.part_id).toBeUndefined()
    expect(body.product_code).toBeUndefined()
    expect(body.geometry.volume_mm3).toBe(101910)
    expect(body.geometry.length_mm).toBeNull()
    expect(tile('Total for the batch')).toHaveTextContent('INR 4,520')
  })

  it('says the STEP reader is off when the options say so (typed geometry at once)', async () => {
    const fetch = await openPage({ '/api/cost/options': { body: { ...OPTIONS, step_reader: false } } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload a STEP file' }))
    expect(document.querySelector('[data-reader-off]')).toHaveTextContent('The STEP reader is not running right now')
    expect(screen.getByRole('form', { name: 'Typed geometry' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('form', { name: 'Typed geometry' })).getByRole('button', { name: 'Use this geometry' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Type at least the volume or a weight.')
    expect(fetch.mock.calls.some(([url]) => url === '/api/cost/step')).toBe(false)
  })

  it('lists the recent estimates', async () => {
    await openPage()
    const table = await screen.findByRole('table', { name: 'Recent estimates' })
    const row = within(table).getAllByRole('row')[1]
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(['09-Dec-2026, 10:15 AM', 'FG01484', 'EN8', '20', 'INR 226', 'INR 4,520'])
  })

  it('says so when there are no estimates yet, and shows a red box with "Try again" when the data cannot be read', async () => {
    const fetch = fakeFetch(replies({
      '/api/cost/history': { body: { estimates: [] } },
      '/api/cost/parts': { status: 503, body: { detail: 'MySQL is not reachable.' } },
    }))
    renderAt('/cost', <CostPage />)
    expect(await screen.findByText('No estimates yet.')).toBeInTheDocument()
    expect(await screen.findByText('MySQL is not reachable.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(callsTo(fetch, '/api/cost/parts', 'GET')).toHaveLength(2))
  })

  it('is in the menu (Tools) for every user, lit on its page, with its title', async () => {
    fakeFetch({ '/api/me': { body: ASHA }, ...replies() })
    window.history.pushState(null, '', '/cost')
    render(<App />)
    const link = await screen.findByRole('link', { name: 'Cost Estimator' }, { timeout: 4000 })
    expect(link).toHaveAttribute('href', '/cost')
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(within(screen.getByRole('group', { name: 'Tools' })).getByRole('link', { name: 'Cost Estimator' })).toBe(link)
    expect(screen.getByRole('heading', { level: 1, name: 'Cost Estimator' })).toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('Cost Estimator · SS Manufacturing'))
    expect(await screen.findByRole('list', { name: 'Parts' })).toBeInTheDocument()
  })
})
