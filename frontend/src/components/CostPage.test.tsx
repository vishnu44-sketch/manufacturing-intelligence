// 09-Dec: the Cost Estimator (/cost, every user): the banner (18-Dec: no demo words anywhere), a STEP upload (the
// geometry read from it; a 503 = the STEP reader is off -> typed geometry; 22-Dec: step 1 is only the upload - no part
// cards, search, badges or "Missing: ..." text), the estimate's breakdown (the plan's worked
// example: 0.8 kg x INR 120 = 96; one operation, 60 min setup + 10 min run at INR 600/h, batch 20 -> 130; total 226,
// batch 4,520), the missing-inputs message, the what-if at 20 vs 100 parts (226 vs 202), the recent estimates, the
// menu item and the page's title. fetch is a fake (no server); the fake estimate applies the plan's costing rule.
// 10-Dec: the SAP item's product link - "Used in" (finished products of the manufacturing BOM), "Not in the BOM", and
// "not available" when the BOM can't be read.
// 22-Dec redesign: KPI tiles and charts instead of text - the page's KPI row, the estimate's 5 tiles and 2 charts, the
// calculation and the route's operations behind "Show ..." toggles, the what-if chart, and "Where this part is used"
// (tiles, products by family, the product table only behind "Show the N products", paged, no routing codes).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { CostEstimate, CostEstimateRequest, CostHistoryReply, CostOptions, CostPart, CostPrice } from '../costTypes'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import CostPage from './CostPage'
import { money } from './costShared'
import { shortProductName } from './costProductLink'
import { charts } from '../test/fakeEcharts'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

// 18-Dec owner rule: no demo / simulated / synthetic word on the page (22-Dec: nor sample data / generated / real data)
const DEMO_WORDS = /\b(demo|simulated|simulation|synthetic|sample data|generated|real data)\b/i

/** Every word on the page a person can see or hear: the text, the labels and the tooltips. */
function pageWords(): string {
  const attrs = [...document.querySelectorAll('[aria-label], [title]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}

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
  const rate = OPTIONS.materials.find((m) => m.grade === body.material_grade)?.inr_per_kg ?? 95 // 16-Dec: FC200 of the newer tests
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
    assumptions: ['Rates and times are reference values.', 'Setup time is shared over the batch.'],
    simulated: true,
  }
}

/** The STEP reader's reply to an upload: the shaft's geometry (no SAP item matched from the file name). */
const SHAFT_STEP = { geometry: SHAFT.geometry!, warnings: [], matched_product_code: null }

function replies(extra: Replies = {}): Replies {
  return {
    '/api/cost/options': { body: OPTIONS },
    '/api/cost/parts': { body: { parts: [SHAFT, BUSH] } },
    '/api/cost/history': { body: HISTORY },
    '/api/cost/step': { body: SHAFT_STEP },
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
  fireEvent.click(await screen.findByRole('radio', { name: /Single part/ }))
  await screen.findByLabelText('For SAP item (optional)')
  return fetch
}

/** Uploads a STEP file in step 1 (for an SAP item, when given) and waits for its summary. */
async function upload(name = 'shaft.step', forCode = '') {
  if (forCode) fireEvent.change(screen.getByLabelText('For SAP item (optional)'), { target: { value: forCode } })
  fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], name)] } })
  await screen.findByText(`STEP file ${name}`)
}

/** Waits for the estimate's tiles. */
const estimated = () => waitFor(() => expect(tile('Total per part')).not.toBeNull())

/** Opens a "Show ..." toggle. */
const show = (name: RegExp | string) => fireEvent.click(screen.getByRole('button', { name }))

async function estimateShaft() {
  await upload('shaft.step', 'FG01484')
  fireEvent.click(await screen.findByRole('button', { name: 'Estimate' }))
  await estimated()
}

/** The sentence a drawn chart gives screen readers. */
const chartText = async (key: string) => {
  const box = await waitFor(() => {
    const img = document.querySelector(`[data-cost-chart="${key}"] [role="img"]`)
    expect(img).not.toBeNull()
    return img as HTMLElement
  }, { timeout: 5000 }) // the chart code loads lazily: slow when every file runs at once
  return box.getAttribute('aria-label') ?? ''
}

describe('Cost Estimator: the material price (23-Dec)', () => {
  const price = (inr: number, notes: string[] = []): CostPrice => ({
    kind: 'market', label: 'Market price', inr, notes, name: 'EN8 bright bar', unit: 'INR/kg', low: 60, high: 90, gst: 'Before GST', read_on: '2026-12-23',
    sources: [{ title: 'Steel dealer list', url: 'https://example.com/en8', price: '', note: '' }],
  })
  const forms = (bar: number, casting: number) => ({ '': price(casting), casting: price(casting), bar: price(bar), plate: price(casting) })
  const options = { ...OPTIONS, materials: [{ ...OPTIONS.materials[0], prices: forms(69, 80) }, { ...OPTIONS.materials[1], prices: forms(202, 380) }] }
  const shaft = { ...SHAFT, raw_material: { grade: 'EN8', grade_name: '', stock_form: 'Round bar 30 mm', name: 'EN8', form: 'bar' as const, usable: true } }
  const open = () => openPage({ '/api/cost/options': { body: options }, '/api/cost/parts': { body: { parts: [shaft, { ...BUSH, material_grade: 'SS304', raw_material: { ...shaft.raw_material, grade: 'SS304' } }] } } })

  it('offers each material at the price of the part\'s stock form, with its label and sources', async () => {
    await open()
    await upload('shaft.step', 'FG01484')
    expect(screen.getByLabelText('Material')).toHaveTextContent('EN8 · INR 69.00/kg')
    fireEvent.click(screen.getByRole('button', { name: /^Market price: EN8/ }))
    expect(await screen.findByRole('link', { name: /Steel dealer list/ })).toHaveAttribute('href', 'https://example.com/en8')
  })

  it('sends a typed price with this estimate and its batch sizes, never with the second material, and drops it on a reset', async () => {
    const fetch = await open()
    await upload('shaft.step', 'FG01484')
    const field = screen.getByLabelText(/^Your material price/)
    fireEvent.change(field, { target: { value: '-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    expect(screen.getByText(/a material price above 0/)).toBeInTheDocument()
    fireEvent.change(field, { target: { value: '100' } })
    expect(screen.getByText('Your price')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    await estimated()
    fireEvent.click(screen.getByRole('button', { name: 'Compare' }))
    await screen.findByRole('table', { name: 'What-if comparison' })
    fireEvent.change(screen.getByLabelText('Second material (optional)'), { target: { value: 'SS304' } })
    fireEvent.click(screen.getByRole('button', { name: 'Compare' }))
    await waitFor(() => expect(callsTo(fetch, '/api/cost/estimate')).toHaveLength(7))
    const sent = callsTo(fetch, '/api/cost/estimate') as CostEstimateRequest[]
    expect(sent.map((b) => [b.material_grade, b.inr_per_kg])).toEqual([
      ...Array.from({ length: 5 }, () => ['EN8', 100]), ['SS304', undefined], ['SS304', undefined]])
    fireEvent.click(screen.getByRole('button', { name: 'Use the market price, INR 69.00' }))
    expect(field).toHaveValue(null)
  })
})

describe('Cost Estimator (09-Dec)', () => {
  it('formats money in INR with Indian grouping', () => {
    expect(money(4520)).toBe('INR 4,520')
    expect(money(226)).toBe('INR 226')
    expect(money(1234567.891)).toBe('INR 12,34,567.89')
    expect(money(null)).toBe('-')
  })

  it('shows the banner: what the page does, and that the costing rule can be adapted', async () => {
    await openPage()
    const banner = screen.getByRole('note', { name: 'About this page' })
    expect(banner).toHaveTextContent('Estimates manufacturing cost from a STEP file')
    expect(banner).toHaveTextContent("adapted to the company's own")
    expect(banner).not.toHaveTextContent(DEMO_WORDS)
  })

  it('no demo / simulated / synthetic word anywhere, with a STEP file uploaded and estimated (18-Dec owner rule)', async () => {
    await openPage()
    expect(pageWords()).not.toMatch(DEMO_WORDS)
    await estimateShaft()
    expect(pageWords()).not.toMatch(DEMO_WORDS)
    show('Show how it was calculated')
    show(/Show the route's/)
    await chartText('cost-heads')
    expect(pageWords()).not.toMatch(DEMO_WORDS)
    // the server's texts go through the safety net: "Trained on 240 simulated cases." -> "Trained on 240 cases."
    expect(document.querySelector('[data-model-line]')).toHaveTextContent('Trained on 240 cases.')
    // the material's rate line, and every option of the selects
    const options = [...document.querySelectorAll('option')].map((o) => o.textContent ?? '')
    expect(options.join(' ')).not.toMatch(DEMO_WORDS)
  })

  it('step 1, Single part, is only the STEP upload: no part cards, search, badges or "Missing" text; the KPI row', async () => {
    await openPage()
    const step1 = section(/Part and drawing/)
    expect(step1).toHaveTextContent('Choose what you want to cost, then its STEP file')
    expect(within(step1).getByRole('button', { name: 'Choose a STEP file' })).toBeInTheDocument()
    expect(within(step1).getByRole('button', { name: 'Type the geometry instead' })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Parts' })).toBeNull()
    expect(screen.queryByRole('searchbox')).toBeNull()
    expect(screen.queryByRole('button', { name: /Pick a part|Upload a STEP file|FG01484|Show \d+ more/ })).toBeNull()
    expect(document.querySelector('[data-part], [data-part-missing], [data-parts-more]')).toBeNull()
    expect(document.body).not.toHaveTextContent(/Missing:|Engineering confirmed|no STEP|DRG-1484|Drawing DRG/)
    // the SAP items stay offered by name for the upload
    const options = within(screen.getByLabelText('For SAP item (optional)')).getAllByRole('option').map((o) => o.textContent)
    expect(options).toEqual(['No SAP item - a new design', 'FG01484 · Pump shaft 25 mm', 'FG01500 · Bearing bush'])

    // the page's KPI row (22-Dec: instead of the long model line next to the section title) - no parts tile
    const overview = screen.getByRole('group', { name: 'Cost Estimator at a glance' })
    expect(tile('Parts set up for costing')).toBeNull()
    expect(tile('Materials with a rate')).toHaveTextContent('INR 120.00 – INR 260.00 per kg')
    expect(tile('Manufacturing routes')).toHaveTextContent('1 operations in all')
    expect(within(overview).getByText('±INR 6.50')).toBeInTheDocument()
    expect(document.querySelector('[data-cost-model]')).toHaveTextContent('trained on 240 past jobs · held-out designs MAE INR 6.50 per part')
    // nothing to estimate before an upload
    expect(screen.queryByRole('button', { name: 'Estimate' })).toBeNull()
  })

  it("shows an upload for an SAP item with its geometry, and that item's route and material already chosen", async () => {
    await openPage()
    await upload('shaft.step', 'FG01484')
    expect(document.querySelector('[data-subject-for]')).toHaveTextContent('For SAP item FG01484 · Pump shaft 25 mm')
    expect(document.querySelector('[data-subject]')).not.toHaveTextContent(/Drawing|DRG-1484|Engineering confirmed/)
    const geometry = geometryBox()
    expect(geometry).toHaveTextContent('1,01,910 mm³')
    expect(geometry).toHaveTextContent('24,500 mm²')
    expect(geometry).toHaveTextContent('180 × 30 × 30 mm')
    expect(geometry).toHaveTextContent('0.8 kg')
    expect(screen.getByLabelText('Material')).toHaveValue('EN8')
    expect(screen.getByLabelText('Route')).toHaveValue('7')
    expect(screen.getByLabelText('Batch size (parts)')).toHaveValue(20)
    expect(screen.getByLabelText('Raw stock weight per part (kg, optional)')).toHaveValue(0.8)
    // the route's operations, folded away until asked for
    expect(screen.queryByRole('table', { name: 'Operations of Shaft turning' })).toBeNull()
    show("Show the route's 1 operation")
    const ops = screen.getByRole('table', { name: 'Operations of Shaft turning' })
    expect(ops).toHaveTextContent('CNC turning')
    expect(ops).toHaveTextContent('INR 600')
  })

  it('estimates the plan\'s worked example: 96 + 130 = INR 226 per part, INR 4,520 for 20 parts', async () => {
    const fetch = await openPage()
    await estimateShaft()
    expect(callsTo(fetch, '/api/cost/estimate')).toEqual([
      { geometry: SHAFT.geometry, product_code: 'FG01484', route_id: 7, stock_weight_kg: 0.8, material_grade: 'EN8', batch_qty: 20 },
    ])
    expect(tile('Material per part')).toHaveTextContent('INR 96')
    expect(tile('Machining per part')).toHaveTextContent('INR 130')
    expect(tile('Total per part')).toHaveTextContent('INR 226')
    expect(tile('Total for the batch')).toHaveTextContent('INR 4,520')
    expect(tile('Total for the batch')).toHaveTextContent('20 parts')
    // 22-Dec: the shares, the ML tile with its range, and the two charts
    expect(tile('Material per part')).toHaveTextContent('EN8 · 42.5 % of the cost')
    expect(tile('Machining per part')).toHaveTextContent('1 operation · 57.5 % of the cost')
    expect(document.querySelector('[data-ml-tile]')).toHaveTextContent(
      'INR 128.00machining per part · range INR 121.50 – INR 134.50 · −INR 2.00 vs the rule')
    expect(await chartText('cost-heads')).toBe('Cost per part by head: Material (EN8) INR 96; CNC turning INR 130.')
    expect(await chartText('operation-time')).toBe(
      'Machining minutes per part by operation: Setup (shared over 20 parts) CNC turning 3 min; Run CNC turning 10 min.')
    expect(charts.filter((c) => !c.disposed).map((c) => c.types()[0]).sort()).toEqual(['bar', 'pie'])
    // the calculation is folded away until asked for
    expect(document.querySelector('[data-calculation]')).toBeNull()
    show('Show how it was calculated')
    expect(document.querySelector('[data-material-line]')).toHaveTextContent('0.8 kg (raw stock weight) × INR 120.00/kg = INR 96.00 per part')
    const row = document.querySelector('[data-operation="10"]') as HTMLElement
    const cells = within(row).getAllByRole('cell').map((c) => c.textContent)
    expect(cells).toEqual(['10', 'CNC turningCNC-01', '60', 'INR 30.00', '10', 'INR 600.00', 'INR 130.00'])
    expect(document.querySelector('[data-model-line]')).toHaveTextContent(
      'STEP-Based ML EstimateMachining INR 128.00 per part · Rule-Based Cost machining INR 130.00 (−INR 2.00) · held-out error ±INR 6.50 per part')
    expect(document.querySelector('[data-model-line]')).toHaveTextContent('Trained on 240 cases.')
    expect(within(screen.getByRole('list', { name: 'Assumptions' })).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['Rates and times are reference values.', 'Setup time is shared over the batch.'])
    expect(document.querySelector('[data-breakdown]')).not.toHaveTextContent(DEMO_WORDS)
    // the recent estimates are read again after an estimate
    expect(callsTo(fetch, '/api/cost/history', 'GET')).toHaveLength(2)
  })

  it('says what is missing when the server cannot estimate (ok false), and asks for a route first', async () => {
    const fetch = await openPage({
      '/api/cost/estimate': { body: { ...ruleEstimate({ material_grade: 'EN8', route_id: 7, batch_qty: 20 }), ok: false, missing: ['approved drawing', 'geometry'], material: null, operations: [], total_per_part: null, batch_total: null, machining_per_part: null, model: null } },
    })
    await upload('bush.step', 'FG01500')
    // 22-Dec: no "<item> still misses some costing inputs" box any more
    expect(screen.queryByText(/still misses some costing inputs/)).toBeNull()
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
    expect(callsTo(fetch, '/api/cost/estimate')).toEqual([
      { geometry: SHAFT.geometry, product_code: 'FG01500', route_id: 7, stock_weight_kg: 0.8, material_grade: 'EN8', batch_qty: 20 },
    ])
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
      ['EN8', '20', 'INR 96.00', 'INR 130.00', 'INR 226.00', '-', 'INR 4,520.00'],
      ['EN8', '100', 'INR 96.00', 'INR 106.00', 'INR 202.00', '−INR 24.00', 'INR 20,200.00'],
    ])
    expect(await chartText('whatif')).toBe('Cost per part by case: Material EN8 · 20 parts INR 96; Material EN8 · 100 parts INR 96; '
      + 'Machining EN8 · 20 parts INR 130; Machining EN8 · 100 parts INR 106.')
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
    await estimated()
    expect(callsTo(fetch, '/api/cost/estimate')[0]).toEqual({
      geometry: { volume_mm3: 88000, surface_area_mm2: 21000, length_mm: 160, width_mm: 28, height_mm: 28, finished_weight_kg: 0.69, stock_weight_kg: null },
      product_code: 'FG01484', route_id: 7, stock_weight_kg: 0.8, material_grade: 'EN8', batch_qty: 20,
    })
    expect(tile('Total per part')).toHaveTextContent('INR 226')
  })

  it('refuses a file that is not a STEP file before sending it', async () => {
    const fetch = await openPage()
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['x'], 'drawing.pdf')] } })
    expect(screen.getByRole('alert')).toHaveTextContent('Choose a STEP file (.step or .stp).')
    expect(fetch.mock.calls.some(([url]) => url === '/api/cost/step')).toBe(false)
  })

  it('offers typed geometry when the STEP reader answers 503, and estimates from it', async () => {
    const fetch = await openPage({ '/api/cost/step': { status: 503, body: { detail: 'The STEP reader is not running.' } } })
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], 'new.stp')] } })
    expect(await screen.findByText(/The STEP reader is not running right now/)).toBeInTheDocument()
    // 22-Dec (owner): the upload button stays; the warning and the typed form show below it
    expect(screen.getByRole('button', { name: 'Choose a STEP file' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Hide the geometry form' })).toHaveAttribute('aria-expanded', 'true')
    const form = screen.getByRole('form', { name: 'Typed geometry' })
    const button = screen.getByRole('button', { name: 'Choose a STEP file' })
    const warning = document.querySelector('[data-reader-off]') as HTMLElement
    expect(button.compareDocumentPosition(warning) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(warning.compareDocumentPosition(form) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    fireEvent.change(within(form).getByLabelText('Volume (mm³)'), { target: { value: '101910' } })
    fireEvent.change(within(form).getByLabelText('Raw stock weight (kg)'), { target: { value: '0.8' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Use this geometry' }))
    expect(screen.getByText('Typed geometry')).toBeInTheDocument()
    expect(geometryBox()).toHaveTextContent('1,01,910 mm³')
    // a new design: the material and the route are chosen by hand
    fireEvent.change(screen.getByLabelText('Material'), { target: { value: 'EN8' } })
    fireEvent.change(screen.getByLabelText('Route'), { target: { value: '7' } })
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    await estimated()
    const body = callsTo(fetch, '/api/cost/estimate')[0]
    expect(body.part_id).toBeUndefined()
    expect(body.product_code).toBeUndefined()
    expect(body.geometry.volume_mm3).toBe(101910)
    expect(body.geometry.length_mm).toBeNull()
    expect(tile('Total for the batch')).toHaveTextContent('INR 4,520')
  })

  it('says the STEP reader is off when the options say so (typed geometry at once)', async () => {
    const fetch = await openPage({ '/api/cost/options': { body: { ...OPTIONS, step_reader: false } } })
    expect(document.querySelector('[data-reader-off]')).toHaveTextContent('The STEP reader is not running right now')
    // 22-Dec (owner): the upload button is always there, the warning below it
    expect(screen.getByRole('button', { name: 'Choose a STEP file' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Hide the geometry form' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('form', { name: 'Typed geometry' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('form', { name: 'Typed geometry' })).getByRole('button', { name: 'Use this geometry' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Type at least the volume or a weight.')
    expect(fetch.mock.calls.some(([url]) => url === '/api/cost/step')).toBe(false)
  })

  // 23-Dec (owner): the typed-geometry form can be closed again; what was typed is kept
  const typedForm = () => screen.queryByRole('form', { name: 'Typed geometry' })
  it.each([[true, false], [false, true]])('opens, closes and reopens the typed geometry with its values (STEP reader %s)', async (reader, openAtFirst) => {
    await openPage({ '/api/cost/options': { body: { ...OPTIONS, step_reader: reader } } })
    if (!openAtFirst) {
      expect(typedForm()).toBeNull()
      const button = screen.getByRole('button', { name: 'Type the geometry instead' })
      expect(button).toHaveAttribute('aria-expanded', 'false')
      fireEvent.click(button)
    }
    const hide = screen.getByRole('button', { name: 'Hide the geometry form' })
    expect(hide).toHaveAttribute('aria-expanded', 'true')
    expect(hide).toHaveAttribute('aria-controls', typedForm()!.id)
    fireEvent.change(within(typedForm()!).getByLabelText('Volume (mm³)'), { target: { value: '5000' } })
    fireEvent.click(hide)
    expect(typedForm()).toBeNull()
    expect(screen.getByRole('button', { name: 'Choose a STEP file' })).toBeInTheDocument()
    const warning = document.querySelector('[data-reader-off]')
    if (reader) expect(warning).toBeNull()
    else expect(warning).toHaveTextContent("Type the part's geometry instead.")
    fireEvent.click(screen.getByRole('button', { name: 'Type the geometry instead' }))
    expect(within(typedForm()!).getByLabelText('Volume (mm³)')).toHaveValue(5000)
    if (!reader) expect(warning).toHaveTextContent("Type the part's geometry below instead.")
  })

  it('a new 503 upload opens the closed form again', async () => {
    await openPage({ '/api/cost/step': { status: 503, body: { detail: 'The STEP reader is not running.' } } })
    const upload = () => fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], 'new.stp')] } })
    upload()
    fireEvent.click(await screen.findByRole('button', { name: 'Hide the geometry form' }))
    expect(typedForm()).toBeNull()
    upload()
    expect(await screen.findByRole('form', { name: 'Typed geometry' })).toBeInTheDocument()
  })

  it('lists the recent estimates: the SAP item and the material with their names, a code alone when no name is known', async () => {
    const { estimates } = HISTORY
    fakeFetch(replies({
      '/api/cost/options': { body: { ...OPTIONS, materials: OPTIONS.materials.map((m) => (m.grade === 'EN8' ? { ...m, description: 'Medium carbon steel' } : m)) } },
      '/api/cost/history': { body: { estimates: [...estimates, { ...estimates[0], id: 6, product_code: 'RM9999', material_grade: 'SS304' }] } },
    }))
    renderAt('/cost', <CostPage />)
    const table = await screen.findByRole('table', { name: 'Recent estimates' })
    const cells = (i: number) => within(within(table).getAllByRole('row')[i]).getAllByRole('cell').map((c) => c.textContent)
    await waitFor(() => expect(cells(1)).toEqual(['09-Dec-2026, 10:15 AM', 'FG01484 Pump shaft 25 mm', 'EN8 · Medium carbon steel', '20', 'INR 226.00', 'INR 4,520.00']))
    expect(cells(2).slice(1, 3)).toEqual(['RM9999', 'SS304'])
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
    expect(within(screen.getByRole('group', { name: 'Intelligence' })).getByRole('link', { name: 'Cost Estimator' })).toBe(link)
    expect(screen.getByRole('heading', { level: 1, name: 'Cost Estimator' })).toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('Cost Estimator · SS Manufacturing'))
    expect(await screen.findByRole('radio', { name: /Whole pump/ })).toBeChecked()
  })
})

// ------------------------------------------------------------------------------------------------ 10-Dec: product link

const SIM = 'The finished products whose manufacturing bill of materials uses this part, with the quantity per unit.'
const ROTOR: CostPart = {
  ...SHAFT, part_id: 8, product_code: 'RM0008', description: 'Rotor SPCC type 8', drawing_no: 'SIM-RM0008', revision: 'A',
  item_master: { description: 'Rotor SPCC type 8', item_group: 'Raw material', category: null, hsn_code: '84139190' },
  item_master_read: true,
  used_in: {
    status: 'linked', simulated: true, source: 'Manufacturing BOM', text: SIM,
    products: [
      { product_code: 'FG02344', description: 'Hydraulic motor TX-123-2C 3.7kW (415V 50Hz)', family: 'Hydraulic motor', category: 'Hydraulic motors', qty_per_unit: 1.04, uom: 'EA', path: ['SA-HMR-123L', 'MC-HMRT-RM0008'], from_date: null },
      { product_code: 'FG00849', description: 'Trochoid pump PR-123-2C 7.5kW (415V 50Hz)', family: 'Trochoid pump', category: 'Trochoid pumps', qty_per_unit: 1.04, uom: 'EA', path: ['SA-TPH-123L', 'MC-TPRT-RM0008'], from_date: null },
      { product_code: 'FG01241', description: 'Trochoid pump VT-368-2C 0.75kW (415V 50Hz)', family: 'Trochoid pump', category: 'Trochoid pumps', qty_per_unit: 2.08, uom: 'EA', path: ['SA-TPH-368S', 'MC-TPRT-RM0008'], from_date: '2027-01-01' },
    ],
  },
}
const LONE: CostPart = {
  ...BUSH, part_id: 12, product_code: 'RM0012', description: 'Rotor ADC12 type 12',
  item_master: { description: 'Rotor ADC12 type 12', item_group: 'Raw material', category: null, hsn_code: '84139190' },
  item_master_read: true,
  used_in: { status: 'not_in_bom', simulated: true, source: 'Manufacturing BOM', text: "Not in the BOM: no finished product's bill of materials uses this part.", products: [] },
}
const UNREAD: CostPart = {
  ...BUSH, part_id: 13, product_code: 'RM0013', description: 'Casing FC200 type 13', item_master: null, item_master_read: false,
  used_in: { status: 'unavailable', simulated: true, source: 'Manufacturing BOM', text: "The product link is not available right now (the bill of materials can't be read).", products: [] },
}

async function openLinked() {
  fakeFetch(replies({ '/api/cost/parts': { body: { parts: [ROTOR, LONE, UNREAD] } } }))
  renderAt('/cost', <CostPage />)
  fireEvent.click(await screen.findByRole('radio', { name: /Single part/ }))
  await screen.findByLabelText('For SAP item (optional)')
}

describe('Cost Estimator - the product link (10-Dec, 22-Dec tiles and chart)', () => {
  it('shortens a product name', () => {
    expect(shortProductName('Coolant pump CP-166-3A 7.5kW (415V 50Hz)')).toBe('Coolant pump CP-166-3A')
    expect(shortProductName('Gearbox')).toBe('Gearbox')
  })

  it('shows where the upload\'s SAP item is used as tiles and a chart - the product list only behind a toggle, no text dump', async () => {
    await openLinked()
    await upload('rotor.step', 'RM0008')
    // the old text dump is gone: no item master line, no dot-separated product lines, no routing codes
    expect(document.querySelector('[data-product-link], [data-item-master], [data-estimate-part]')).toBeNull()
    expect(document.body).not.toHaveTextContent('Item master')
    expect(document.body).not.toHaveTextContent('SA-HMR-123L')
    expect(document.body).not.toHaveTextContent('per unit (with scrap)')
    const usage = section(/Where this part is used/)
    expect(within(usage).queryByRole('table')).toBeNull()
    expect(tile('Used in')).toHaveTextContent('3 products')
    expect(tile('Used in')).toHaveTextContent('1 from a later BOM revision')
    expect(tile('Product families')).toHaveTextContent('2')
    expect(tile('Product families')).toHaveTextContent('largest: Trochoid pumps')
    expect(tile('Quantity per unit')).toHaveTextContent('1.04 – 2.08 EA')
    expect(await chartText('families')).toBe('Products by family: Trochoid pumps 2; Hydraulic motors 1.')
    expect(usage).not.toHaveTextContent(DEMO_WORDS)

    // the toggle opens a compact table
    show('Show the 3 products')
    const table = within(usage).getByRole('table', { name: 'Products that use RM0008' })
    const rows = within(table).getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell').map((c) => c.textContent))
    expect(rows).toEqual([
      ['FG02344', 'Hydraulic motor TX-123-2C', 'Hydraulic motors', '1.04 EA', 'now'],
      ['FG00849', 'Trochoid pump PR-123-2C', 'Trochoid pumps', '1.04 EA', 'now'],
      ['FG01241', 'Trochoid pump VT-368-2C', 'Trochoid pumps', '2.08 EA', '2027-01-01'],
    ])
    expect(usage).not.toHaveTextContent('MC-HMRT-RM0008')
    show('Hide the 3 products')
    expect(within(usage).queryByRole('table')).toBeNull()

    // drill down: a family's bar shows only its products
    const chart = charts.filter((c) => !c.disposed).find((c) => c.dom.closest('[data-cost-chart="families"]'))!
    const click = chart.on.mock.calls.find(([name]) => name === 'click')![1] as (p: unknown) => void
    click({ dataIndex: 0 })
    await waitFor(() => expect(within(usage).getByRole('table')).toBeInTheDocument())
    expect(within(within(usage).getByRole('table')).getAllByRole('row')).toHaveLength(3) // header + 2 trochoid pumps
    expect(screen.getByRole('button', { name: 'Hide the 2 products of Trochoid pumps' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show every family' }))
    expect(within(within(usage).getByRole('table')).getAllByRole('row')).toHaveLength(4)
  })

  it('pages a long product list 10 rows at a time', async () => {
    const many: CostPart = {
      ...ROTOR,
      used_in: {
        ...ROTOR.used_in!,
        products: Array.from({ length: 23 }, (_, i) => ({
          product_code: `FG${String(1000 + i).padStart(5, '0')}`, description: `Gear pump GP-${i} 2.2kW (415V 50Hz)`,
          family: 'Gear pump', category: i % 2 ? 'Gear pumps' : 'Cast-iron gear pumps', qty_per_unit: 1.04, uom: 'EA', path: ['SA-X', 'MC-Y'], from_date: null,
        })),
      },
    }
    fakeFetch(replies({ '/api/cost/parts': { body: { parts: [many] } } }))
    renderAt('/cost?part=RM0008', <CostPage />)
    await screen.findByLabelText('For SAP item (optional)')
    await upload('rotor.step') // the SAP item named in the address is already chosen
    await waitFor(() => expect(tile('Used in')).toHaveTextContent('23 products'))
    expect(tile('Quantity per unit')).toHaveTextContent('1.04 EA')
    show('Show the 23 products')
    const table = screen.getByRole('table', { name: 'Products that use RM0008' })
    expect(within(table).getAllByRole('row')).toHaveLength(11)
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByText('Page 2 of 3')).toBeInTheDocument()
    expect(within(screen.getByRole('table', { name: 'Products that use RM0008' })).getAllByRole('row')).toHaveLength(11)
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(within(screen.getByRole('table', { name: 'Products that use RM0008' })).getAllByRole('row')).toHaveLength(4)
    expect(document.body).not.toHaveTextContent('SA-X')
  })

  it('says a part is in no BOM, and "Data unavailable" when the BOM can\'t be read - the page still works', async () => {
    await openLinked()
    await upload('rotor-12.step', 'RM0012')
    expect(tile('Used in')).toHaveTextContent('0 products')
    expect(tile('Used in')).toHaveTextContent('Not in the BOM of any finished product')
    expect(screen.queryByRole('button', { name: /Show the .* products/ })).toBeNull()

    await upload('casing-13.step', 'RM0013')
    expect(tile('Used in')).toHaveTextContent("Data unavailablethe bill of materials can't be read right now")
    expect(tile('Used in')).toHaveAttribute('data-missing')
    expect(screen.getByRole('button', { name: 'Estimate' })).toBeInTheDocument()
  })
})

// 16-Dec: the STEP-based model, part defaults and overrides, step 1's weights and the paise
describe('Cost Estimator - STEP-based estimate (16-Dec)', () => {
  const CASING: CostPart = {
    part_id: 3, product_code: 'RM0011', description: 'Casing FC200 type 11', drawing_no: 'SIM-RM0011', revision: 'A',
    material_grade: 'FC200', has_step: true,
    geometry: { volume_mm3: 2500000, surface_area_mm2: 400000, length_mm: 260, width_mm: 220, height_mm: 180, finished_weight_kg: 18, stock_weight_kg: 21.24 },
    route_id: null, engineering_confirmed: false, simulated: true, missing: [],
  }
  const MORE: CostOptions = {
    ...OPTIONS,
    materials: [...OPTIONS.materials, { grade: 'FC200', density_g_cm3: 7.2, inr_per_kg: 95, rate_date: '2026-12-01', source: 'Demo rate', simulated: true }],
    routes: [
      { ...OPTIONS.routes[0], part_family: 'Shaft' },
      { route_id: 9, name: 'Casing: milling, boring, drilling', part_family: 'Casing', simulated: true,
        operations: [{ seq: 10, operation: 'Face milling', work_centre: 'VMC-2', setup_min_per_batch: 60, run_min_per_part: 12, hourly_rate_inr: 900 }] },
    ],
    model: { trained_at: '2026-12-16T10:00:00', cases: 13392, designs: 372, test_designs: 75, mae_inr_per_part: 27.47, mae_pct: 4.6,
      baseline_mae_inr_per_part: 104.46, note: '', label: 'STEP-Based ML Estimate', retrain_needed: false, simulated_labels: true },
  }
  const open = (extra: Replies = {}) => openPage({ '/api/cost/options': { body: MORE }, '/api/cost/parts': { body: { parts: [SHAFT, BUSH, CASING] } }, ...extra })

  it('labels the rule and the STEP-based model, and shows the model\'s held-out result', async () => {
    await open()
    expect(document.querySelector('[data-cost-model]')).toHaveTextContent(
      'STEP-Based ML Estimate±4.6 %trained on 13,392 past jobs · held-out designs MAE INR 27.47 per part')
    await estimateShaft()
    show('Show how it was calculated')
    show(/Show the route's/)
    expect(document.querySelector('[data-rule-based]')).toHaveTextContent('Rule-Based Cost')
    expect(document.querySelector('[data-rule-formula]')).toHaveTextContent('(Setup / Batch + Run) × Hourly Rate')
    expect(document.querySelector('[data-route-operations]')).toHaveTextContent("Rule-Based Cost · the route's standard times")
    expect(document.querySelector('[data-route-operations]')).not.toHaveTextContent(DEMO_WORDS)
    expect(tile('Total for the batch')).toHaveTextContent('INR 4,520.00INR 226.00 × 20 parts')
  })

  it('says when the saved model must be retrained', async () => {
    await openPage({ '/api/cost/options': { body: { ...MORE, model: { ...MORE.model!, retrain_needed: true, mae_inr_per_part: null } } } })
    expect(document.querySelector('[data-cost-model="retrain"]')).toHaveTextContent('an admin must retrain it')
  })

  it('takes the SAP item\'s material and route by its part type, and marks a change as overridden', async () => {
    await open()
    await upload('casing.step', 'RM0011')
    // no route recorded on the part: the casing route, from the part type (not from the material)
    expect(await screen.findByLabelText(/^Route/)).toHaveValue('9')
    expect(screen.getByLabelText(/^Material/)).toHaveValue('FC200')
    expect(document.querySelector('[data-overridden]')).toBeNull()
    fireEvent.change(screen.getByLabelText(/^Material/), { target: { value: 'SS304' } })
    expect(screen.getAllByText('Overridden from part default')).toHaveLength(1)
    fireEvent.change(screen.getByLabelText(/^Route/), { target: { value: '7' } })
    expect(screen.getAllByText('Overridden from part default')).toHaveLength(2)
    fireEvent.change(screen.getByLabelText(/^Material/), { target: { value: 'FC200' } })
    expect(screen.getAllByText('Overridden from part default')).toHaveLength(1)
  })

  it('matches a STEP file named after a catalog part and pre-selects its material and route', async () => {
    const fetch = await open({
      '/api/cost/step': { body: { geometry: { ...CASING.geometry!, finished_weight_kg: null, stock_weight_kg: null }, warnings: ['Matched to RM0011 from the file name.'], matched_product_code: 'RM0011' } },
    })
    expect(screen.getByLabelText('For SAP item (optional)')).toHaveValue('')
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], 'RM0011_revA.step')] } })
    expect(await screen.findByText('STEP file RM0011_revA.step')).toBeInTheDocument()
    expect(screen.getByText(/For SAP item RM0011/)).toBeInTheDocument()
    expect(screen.getByLabelText(/^Material/)).toHaveValue('FC200')
    expect(screen.getByLabelText(/^Route/)).toHaveValue('9')
    fireEvent.click(screen.getByRole('button', { name: 'Estimate' }))
    await estimated()
    expect(callsTo(fetch, '/api/cost/estimate')[0].product_code).toBe('RM0011')
  })

  it('keeps a new design without an SAP item, and fills in step 1\'s weights as soon as a material is chosen', async () => {
    await open({
      '/api/cost/step': { body: { geometry: { volume_mm3: 1000000, surface_area_mm2: 90000, length_mm: 200, width_mm: 100, height_mm: 50, finished_weight_kg: null, stock_weight_kg: null }, warnings: [], matched_product_code: null } },
    })
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], 'bracket_new.step')] } })
    expect(await screen.findByText('STEP file bracket_new.step')).toBeInTheDocument()
    expect(screen.queryByText(/For SAP item [A-Z]/)).toBeNull()
    expect(screen.getByLabelText('For SAP item (optional)')).toHaveValue('')
    const weight = () => within(geometryBox()).getByText('Finished weight').nextElementSibling
    expect(weight()).toHaveTextContent('-')
    fireEvent.change(screen.getByLabelText(/^Material/), { target: { value: 'FC200' } })
    expect(weight()).toHaveTextContent('7.2 kg')                 // 1,000 cm3 x 7.2 g/cm3
    expect(document.querySelector('[data-weights-for="FC200"]')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/^Material/), { target: { value: 'SS304' } })
    expect(weight()).toHaveTextContent('8 kg')
    fireEvent.change(screen.getByLabelText('Raw stock weight per part (kg, optional)'), { target: { value: '9.5' } })
    expect(within(geometryBox()).getByText('Raw stock weight').nextElementSibling).toHaveTextContent('9.5 kg')
    expect(document.querySelector('[data-overridden]')).toBeNull()   // a new design has no part default
  })
})

describe('Cost Estimator: a part named in the address (22-Dec, the Lifecycle RFQ cost estimate links here)', () => {
  it('/cost?part=<code> lands on the upload with that SAP item pre-selected (any case)', async () => {
    fakeFetch(replies())
    renderAt('/cost?part=fg01500', <CostPage />)
    expect(await screen.findByLabelText('For SAP item (optional)')).toHaveValue('FG01500')
    expect(screen.getByRole('button', { name: 'Choose a STEP file' })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Parts' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Estimate' })).toBeNull()
    await upload('bush.step')
    expect(document.querySelector('[data-subject-for]')).toHaveTextContent('For SAP item FG01500 · Bearing bush')
  })

  it('/cost?part=<unknown code> lands on the upload without an SAP item', async () => {
    fakeFetch(replies())
    renderAt('/cost?part=XX9999', <CostPage />)
    expect(await screen.findByLabelText('For SAP item (optional)')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Choose a STEP file' })).toBeInTheDocument()
  })

  it('/cost?part=RM0008 then an upload shows its cost inputs and where it is used', async () => {
    fakeFetch(replies({ '/api/cost/parts': { body: { parts: [LONE, ROTOR] } } }))
    renderAt('/cost?part=RM0008', <CostPage />)
    expect(await screen.findByLabelText('For SAP item (optional)')).toHaveValue('RM0008')
    await upload('rotor.step')
    expect(screen.getByRole('button', { name: 'Estimate' })).toBeInTheDocument()
    expect(section(/Where this part is used/)).toBeInTheDocument()
    expect(tile('Used in')).toHaveTextContent('3 products')
    expect(document.body).not.toHaveTextContent('SIM-RM0008')
    expect(pageWords()).not.toMatch(DEMO_WORDS)
  })
})
