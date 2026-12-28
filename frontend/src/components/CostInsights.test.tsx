// 22-Dec: the Cost Estimator's raw material names, 2D drawing and operations (costInsights.tsx + the pickers):
// - the STEP upload's "For SAP item" offers only the raw materials used to make our parts, each by its name; the
//   material select shows the grade's name and only the grades those raw materials are made of;
// - an upload for an SAP item without its own views: that item's 2D drawing (front / top / side as images, a click
//   enlarges one; "2D view unavailable - <reason>" when it can't be drawn) and its operations (shop order, machine,
//   run minutes, 3 tiles);
// - an upload brings its own drawing and operations; typed geometry falls back to what its size says;
// - "Operations by part": tiles, two charts with "Details" toggles (closed by default), a bar's click filters the
//   parts, the top 3 parts then "Show N more", the upload's SAP item listed first; no demo / data-source words anywhere.
// fetch is a fake (no server).
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { CostDrawing, CostOperationsReply, CostOptions, CostPart, CostPartOperation, CostStepReply } from '../costTypes'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { charts } from '../test/fakeEcharts'
import { renderAt } from '../test/render'
import CostPage from './CostPage'
import { sizeOperations } from './costInsights'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const DEMO_WORDS = /\b(demo|simulated|simulation|synthetic|sample data|generated|real data|routing)\b/i
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect x="1" y="1" width="8" height="8"/></svg>'

function part(id: number, code: string, description: string, grade: string, usable: boolean, extra: Partial<CostPart> = {}): CostPart {
  return {
    part_id: id, product_code: code, description, drawing_no: `SIM-${code}`, revision: 'A', material_grade: grade, has_step: true,
    geometry: { volume_mm3: 150000, surface_area_mm2: 20000, length_mm: 250, width_mm: 30, height_mm: 30, finished_weight_kg: 1.1, stock_weight_kg: 1.8 },
    route_id: 1, engineering_confirmed: false, simulated: true, missing: [],
    raw_material: {
      grade, grade_name: grade === 'FC200' ? 'Grey cast iron' : 'Aluminium die-cast alloy', stock_form: grade === 'FC200' ? 'Round bar 35 mm x 256 mm' : 'Die casting',
      name: grade === 'FC200' ? 'Grey cast iron · Round bar 35 mm x 256 mm' : 'Aluminium die-cast alloy · Die casting', usable,
    },
    ...extra,
  }
}

const PARTS = [
  part(1, 'RM0002', 'Shaft FC200 type 2', 'FC200', true),
  part(2, 'RM0004', 'Rotor ADC12 type 4', 'ADC12', true),
  part(3, 'RM0005', 'Rotor ADC12 type 5', 'ADC12', true),
  part(4, 'RM0012', 'Rotor ADC12 type 12', 'ADC12', true),
  part(5, 'RM0099', 'Old bracket type 99', 'FC200', false),
]

const OPTIONS: CostOptions = {
  materials: [
    { grade: 'ADC12', description: 'Aluminium die-cast alloy', density_g_cm3: 2.7, inr_per_kg: 260, rate_date: '2026-12-01', source: 'Reference rate', simulated: true },
    { grade: 'FC200', description: 'Grey cast iron', density_g_cm3: 7.2, inr_per_kg: 95, rate_date: '2026-12-01', source: 'Reference rate', simulated: true },
    { grade: 'SUS304', description: 'Stainless steel', density_g_cm3: 7.93, inr_per_kg: 310, rate_date: '2026-12-01', source: 'Reference rate', simulated: true },
  ],
  routes: [{ route_id: 1, name: 'Shaft route', part_family: 'Shaft', simulated: true, operations: [] }],
  model: null,
  step_reader: true,
}

const op = (key: string, name: string, machine: string, run: number | null, source: CostPartOperation['source'] = 'routing'): CostPartOperation =>
  ({ key, name, machine, setup_min: run == null ? null : 15, run_min: run, work_centres: run == null ? 0 : 2, source })

const SHAFT_OPS = [op('sawing', 'Sawing', 'Bandsaw', 2.4), op('turning', 'Turning', 'Turning centre', 6.1),
  op('facing', 'Facing', 'Turning centre', null, 'shape'), op('grinding', 'Grinding', 'Cylindrical grinder', 6, 'cost_route'),
  op('deburring', 'Deburring', 'Deburr bench', 1.1), op('inspection', 'Inspection', 'Inspection bench', 1.7)]
const ROTOR_OPS = [op('turning', 'Turning', 'Turning centre', 4.5), op('milling', 'Milling', 'Machining centre', 6, 'cost_route'),
  op('drilling', 'Drilling', 'Drilling machine', 3, 'cost_route')]

const OPERATIONS: CostOperationsReply = {
  status: 'ok',
  parts: [
    { product_code: 'RM0002', description: 'Shaft FC200 type 2', makes: ['Ground pump shaft'], machined_items: 7, operations: SHAFT_OPS, sources: ['routing'] },
    ...['RM0004', 'RM0005', 'RM0012', 'RM0099'].map((code) => ({
      product_code: code, description: `Part ${code}`, makes: ['Finished impeller'], machined_items: 2, operations: ROTOR_OPS, sources: ['routing'],
    })),
  ],
  summary: {
    parts: 5, with_operations: 5, from_routing: 5, turning_centre_parts: 5,
    by_operation: [
      { key: 'sawing', name: 'Sawing', machine: 'Bandsaw', parts: 1, run_min_avg: 2.4 },
      { key: 'turning', name: 'Turning', machine: 'Turning centre', parts: 5, run_min_avg: 4.82 },
      { key: 'milling', name: 'Milling', machine: 'Machining centre', parts: 4, run_min_avg: 6 },
      { key: 'facing', name: 'Facing', machine: 'Turning centre', parts: 1, run_min_avg: null },
    ],
  },
}

const DRAWN: CostDrawing = {
  status: 'ok', from: 'step', reason: '',
  views: [{ key: 'front', label: 'Front', svg: SVG }, { key: 'top', label: 'Top', svg: SVG }, { key: 'side', label: 'Side', svg: SVG }],
}

function replies(extra: Replies = {}): Replies {
  return {
    '/api/cost/options': { body: OPTIONS },
    '/api/cost/parts': { body: { parts: PARTS } },
    '/api/cost/history': { body: { estimates: [] } },
    '/api/cost/operations': { body: OPERATIONS },
    // an upload without its own views or operations: the SAP item's are shown
    '/api/cost/step': { body: { geometry: PARTS[0].geometry!, warnings: [], matched_product_code: null } },
    '/api/cost/drawing?part_id=1': { body: DRAWN },
    '/api/cost/drawing?part_id=2': { body: { status: 'unavailable', from: null, reason: 'The STEP reader is not running right now.', views: [] } },
    ...extra,
  }
}

async function openPage(extra: Replies = {}) {
  const fetch = fakeFetch(replies(extra))
  renderAt('/cost', <CostPage />)
  fireEvent.click(await screen.findByRole('radio', { name: /Single part/ }))
  await screen.findByLabelText('For SAP item (optional)')
  return fetch
}

const section = (name: string) => screen.getByRole('region', { name })
/** Uploads a STEP file for an SAP item and waits for its summary. */
async function pick(code: string) {
  fireEvent.change(screen.getByLabelText('For SAP item (optional)'), { target: { value: code } })
  fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], `${code}.step`)] } })
  await screen.findByText(`STEP file ${code}.step`)
}
const pageWords = () => {
  const attrs = [...document.querySelectorAll('[aria-label], [title], [alt]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''} ${el.getAttribute('alt') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}
const tile = (label: string) => document.querySelector(`[data-tile="${label}"]`) as HTMLElement
const chartText = async (key: string) => {
  const img = await waitFor(() => {
    const found = document.querySelector(`[data-cost-chart="${key}"] [role="img"]`)
    expect(found).not.toBeNull()
    return found as HTMLElement
  }, { timeout: 5000 })
  return img.getAttribute('aria-label') ?? ''
}

describe('Cost Estimator: raw material names, 2D drawing and operations (22-Dec)', () => {
  it('offers only the raw materials used to make our parts, each with its name', async () => {
    await openPage()
    const select = screen.getByLabelText('For SAP item (optional)')
    const texts = within(select).getAllByRole('option').map((o) => o.textContent)
    expect(texts).toEqual([
      'No SAP item - a new design',
      'RM0002 · Shaft FC200 type 2 · Grey cast iron · Round bar 35 mm x 256 mm',
      'RM0004 · Rotor ADC12 type 4 · Aluminium die-cast alloy · Die casting',
      'RM0005 · Rotor ADC12 type 5 · Aluminium die-cast alloy · Die casting',
      'RM0012 · Rotor ADC12 type 12 · Aluminium die-cast alloy · Die casting',
    ])
  })

  it('names each material and offers only the grades our raw materials are made of', async () => {
    await openPage()
    await pick('RM0002')
    const select = await screen.findByLabelText(/^Material/)
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Choose a material', 'ADC12 · Aluminium die-cast alloy · INR 260.00/kg', 'FC200 · Grey cast iron · INR 95.00/kg',
    ])
    expect(select).toHaveValue('FC200')
  })

  it("draws the SAP item's 2D views and its operations in shop order", async () => {
    const fetch = await openPage()
    await pick('RM0002')
    const front = await screen.findByAltText('Front view of RM0002')
    expect(fetch.mock.calls.some(([url]) => url === '/api/cost/drawing?part_id=1')).toBe(true)
    expect(front.getAttribute('src')).toMatch(/^data:image\/svg\+xml;charset=utf-8,%3Csvg/)
    expect(screen.getAllByRole('img', { name: /view of RM0002$/ }).map((img) => img.getAttribute('alt')))
      .toEqual(['Front view of RM0002', 'Top view of RM0002', 'Side view of RM0002'])
    const enlarge = screen.getByRole('button', { name: 'Full screen: Top view' })
    fireEvent.click(enlarge)
    const full = screen.getByRole('dialog', { name: 'Top view · RM0002' })
    expect(within(full).getByRole('img', { name: 'Top view of RM0002' })).toBeInTheDocument()
    fireEvent.click(within(full).getByRole('button', { name: 'Close full screen' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(enlarge).toHaveFocus()

    const ops = document.querySelector('[data-part-operations]') as HTMLElement
    const steps = within(ops).getByRole('list', { name: 'Operations in shop order' })
    expect(within(steps).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      '1SawingBandsaw2.4 min / part', '2TurningTurning centre6.1 min / part', '3FacingTurning centre',
      '4GrindingCylindrical grinder6 min / part', '5DeburringDeburr bench1.1 min / part', '6InspectionInspection bench1.7 min / part',
    ])
    expect(tile('Operations')).toHaveTextContent('6in shop order')
    expect(pageWords()).not.toContain('Ground pump shaft') // 23-Dec: a raw material shows only its own code and name
    expect(tile('Machines')).toHaveTextContent('5incl. a Turning centre')
    expect(tile('Run time per part')).toHaveTextContent('17.3 min5 of 6 operations timed')
  })

  it('says "2D view unavailable" with the reason when the part cannot be drawn', async () => {
    await openPage()
    await pick('RM0004')
    const box = await waitFor(() => {
      const found = document.querySelector('[data-drawing-unavailable]')
      expect(found).not.toBeNull()
      return found as HTMLElement
    })
    expect(box).toHaveTextContent('2D view unavailable - the STEP reader is not running right now')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('opens and closes a short description with "Details" (closed by default)', async () => {
    await openPage()
    await pick('RM0002')
    await screen.findByAltText('Front view of RM0002')
    expect(document.querySelector('[data-details]')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Details of the 2D drawing' }))
    expect(document.querySelector('[data-details]')).toHaveTextContent('grey dashed lines are hidden edges')
    fireEvent.click(screen.getByRole('button', { name: 'Hide details of the 2D drawing' }))
    expect(document.querySelector('[data-details]')).toBeNull()
  })

  it("an uploaded STEP file shows its own drawing and operations", async () => {
    const step: CostStepReply = {
      geometry: { volume_mm3: 1000, surface_area_mm2: 600, length_mm: 120, width_mm: 80, height_mm: 10, finished_weight_kg: null, stock_weight_kg: null },
      warnings: [], matched_product_code: null,
      drawing: { status: 'ok', from: 'step', reason: '', views: [{ key: 'front', label: 'Front', svg: SVG }, { key: 'iso', label: '3D', svg: SVG }] },
      operations: { operations: [op('milling', 'Milling', 'Machining centre', null, 'shape'), op('drilling', 'Drilling', 'Drilling machine', null, 'shape')], sources: ['shape'], makes: [] },
    }
    const fetch = await openPage({ '/api/cost/step': { body: step } })
    const file = new File(['ISO-10303-21;'], 'bracket.step', { type: 'application/octet-stream' })
    fireEvent.change(screen.getByTestId('step-file'), { target: { files: [file] } })
    expect(await screen.findByAltText('3D view of bracket.step')).toBeInTheDocument()
    expect(fetch.mock.calls.some(([url]) => String(url).startsWith('/api/cost/drawing'))).toBe(false)
    const steps = screen.getByRole('list', { name: 'Operations in shop order' })
    expect(within(steps).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['1MillingMachining centre', '2DrillingDrilling machine'])
    expect(tile('Run time per part')).toHaveTextContent('Data unavailable')
  })

  it('typed geometry without an item falls back to what its size says', () => {
    const names = (g: Parameters<typeof sizeOperations>[0]) => sizeOperations(g).map((o) => o.name)
    const base = { volume_mm3: null, surface_area_mm2: null, finished_weight_kg: null, stock_weight_kg: null }
    expect(names({ ...base, length_mm: 250, width_mm: 30, height_mm: 30 })).toEqual(['Turning', 'Facing', 'Grinding', 'Deburring', 'Inspection'])
    expect(names({ ...base, length_mm: 160, width_mm: 160, height_mm: 30 })).toEqual(['Turning', 'Facing', 'Deburring', 'Inspection'])
    expect(names({ ...base, length_mm: 200, width_mm: 150, height_mm: 12 })).toEqual(['Milling', 'Drilling', 'Deburring', 'Inspection'])
    expect(names({ ...base, length_mm: null, width_mm: 150, height_mm: 12 })).toEqual([])
    expect(sizeOperations({ ...base, length_mm: 160, width_mm: 160, height_mm: 30 })[0].machine).toBe('Turning centre')
  })

  it('"Operations by part": tiles, charts, a bar click filters, the top 3 parts then "Show N more", the upload\'s item first', async () => {
    await openPage()
    const box = section('Operations by part')
    expect(tile('Parts with operations')).toHaveTextContent('5 / 5')
    expect(tile('On a turning centre')).toHaveTextContent('5 parts')
    expect(tile('Longest operation')).toHaveTextContent('6 minMilling · Machining centre')
    expect(await chartText('parts-per-operation')).toBe('Parts per operation: Sawing 1; Turning 5; Milling 4; Facing 1.')
    expect(await chartText('operation-minutes')).toBe('Average run minutes per operation: Sawing 2.4 min; Turning 4.82 min; Milling 6 min.')
    expect(within(box).queryByRole('note')).toBeNull()
    fireEvent.click(within(box).getByRole('button', { name: 'Details of Parts per operation' }))
    expect(within(box).getByRole('note')).toHaveTextContent('Click a bar to list only the parts that need it')

    const list = within(box).getByRole('list', { name: 'Parts and their operations' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(3)
    fireEvent.click(within(box).getByRole('button', { name: 'Show 2 more' }))
    expect(within(list).getAllByRole('listitem')).toHaveLength(5)
    // 23-Dec (owner): a raw material's row holds only its own code and name - no arrow, no finished-part name
    expect(within(list).getAllByRole('listitem')[0].firstElementChild).toHaveTextContent(/^RM0002\s*Shaft FC200 type 2$/)
    expect(list.textContent).not.toMatch(/→|Ground pump shaft|Finished impeller/)

    const chart = charts.filter((c) => !c.disposed).find((c) => c.dom.closest('[data-cost-chart="parts-per-operation"]'))!
    const click = chart.on.mock.calls.find(([name]) => name === 'click')![1] as (p: unknown) => void
    click({ dataIndex: 0 })     // Sawing: only the shaft
    await waitFor(() => expect(within(list).getAllByRole('listitem')).toHaveLength(1))
    expect(within(box).getByText('Parts that need Sawing: 1')).toBeInTheDocument()
    fireEvent.click(within(box).getByRole('button', { name: 'Show every part' }))
    expect(within(list).getAllByRole('listitem')).toHaveLength(3)

    expect(within(list).queryByRole('button')).toBeNull() // a row is not a part picker any more
    await pick('RM0004')
    const first = within(list).getAllByRole('listitem')[0]
    expect(first).toHaveAttribute('data-operations-part', 'RM0004') // the upload's SAP item first
    expect(first).toHaveAttribute('data-chosen')
  })

  it("the operations can't be read: \"Data unavailable\" with Try again, the rest of the page works", async () => {
    await openPage({ '/api/cost/operations': { status: 503, body: { detail: 'MySQL is not reachable right now.' } } })
    const box = section('Operations by part')
    expect(tile('Parts with operations')).toHaveTextContent('Data unavailableMySQL is not reachable right now')
    expect(within(box).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    await pick('RM0002')
    // the chosen part still gets operations - from its size
    const steps = await screen.findByRole('list', { name: 'Operations in shop order' })
    expect(within(steps).getAllByRole('listitem')[0]).toHaveTextContent('Turning')
  })

  it('no demo or data-source word anywhere, with a STEP file uploaded and every detail open', async () => {
    await openPage()
    await pick('RM0002')
    await screen.findByAltText('Front view of RM0002')
    await chartText('parts-per-operation')
    for (const button of screen.getAllByRole('button', { name: /^Details of/ })) fireEvent.click(button)
    expect(pageWords()).not.toMatch(DEMO_WORDS)
    expect(pageWords()).not.toMatch(/CNC lathe|CNC-|SAW-01|INSP-/)
  })
})
