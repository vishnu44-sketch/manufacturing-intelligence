// 22-Dec: the Cost Estimator's "View design" (CostDesignView.tsx + charts/MeshViewer.tsx):
// - after a STEP upload the 2D drawing box has "View design"; it sends the file again and opens the 3D model in a
//   popup: Front / Top / Side / 3D / Reset view / Download image, the size and face tiles, "Details" closed;
// - a view button moves the camera; Download saves a PNG on paper; closing (X or Esc) frees the renderer;
// - an upload for an SAP item sends that code too; no 3D model -> the 2D drawing with the reason, else "Design view
//   unavailable"; no WebGL -> the same fallback; typed geometry (no file) has no button; no data-source words.
// fetch is a fake (no server); three's WebGLRenderer and OrbitControls are fakes (jsdom has no WebGL).
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CostDrawing, CostMeshReply, CostOptions, CostPart, CostStepReply } from '../costTypes'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { controlsMade, noWebGL, renderers, resetThree } from '../test/fakeThree'
import { renderAt } from '../test/render'
import CostPage from './CostPage'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('three', async (importOriginal) => ({
  ...(await importOriginal<typeof import('three')>()),
  WebGLRenderer: (await import('../test/fakeThree')).FakeWebGLRenderer,
}))
vi.mock('three/examples/jsm/controls/OrbitControls.js', () => import('../test/fakeThree'))

const DATA_WORDS = /\b(demo|simulated|simulation|synthetic|sample data|generated|real data)\b/i
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect x="1" y="1" width="8" height="8"/></svg>'

function part(id: number, code: string, description: string, extra: Partial<CostPart> = {}): CostPart {
  return {
    part_id: id, product_code: code, description, drawing_no: `SIM-${code}`, revision: 'A', material_grade: 'FC200', has_step: true,
    geometry: { volume_mm3: 150000, surface_area_mm2: 20000, length_mm: 250, width_mm: 30, height_mm: 30, finished_weight_kg: 1.1, stock_weight_kg: 1.8 },
    route_id: 1, engineering_confirmed: false, simulated: true, missing: [],
    raw_material: { grade: 'FC200', grade_name: 'Grey cast iron', stock_form: 'Round bar', name: 'Grey cast iron · Round bar', usable: true },
    ...extra,
  }
}

const PARTS = [part(1, 'RM0002', 'Shaft FC200 type 2'), part(2, 'FG01500', 'Bearing bush', { has_step: false, drawing_no: 'DRG-1500' })]
const OPTIONS: CostOptions = {
  materials: [{ grade: 'FC200', description: 'Grey cast iron', density_g_cm3: 7.2, inr_per_kg: 95, rate_date: '2026-12-01', source: 'Reference rate', simulated: true }],
  routes: [{ route_id: 1, name: 'Shaft route', part_family: 'Shaft', simulated: true, operations: [] }],
  model: null,
  step_reader: true,
}
const VIEWS: CostDrawing = { status: 'ok', from: 'step', reason: '', views: [{ key: 'front', label: 'Front', svg: SVG }, { key: 'iso', label: '3D', svg: SVG }] }
const NO_VIEWS: CostDrawing = { status: 'unavailable', from: null, reason: 'The STEP reader gives no 2D views yet.', views: [] }

function meshReply(from: CostMeshReply['from'] = 'step'): CostMeshReply {
  return {
    status: 'ok', from, reason: '',
    mesh: {
      vertices: [0, 0, 0, 120, 0, 0, 120, 80, 0, 0, 80, 10], indices: [0, 1, 2, 0, 2, 3], triangles: 2,
      bbox: { min: [0, 0, 0], max: [120, 80, 10], size: [120, 80, 10] },
    },
    faces: { total: 9, planar: 7, cylindrical: 2, other: 0 },
  }
}
const UNAVAILABLE: CostMeshReply = { status: 'unavailable', from: null, reason: 'The STEP reader is not running right now.', mesh: null, faces: null }

function stepReply(drawing: CostDrawing): CostStepReply {
  return {
    geometry: { volume_mm3: 1000, surface_area_mm2: 600, length_mm: 120, width_mm: 80, height_mm: 10, finished_weight_kg: null, stock_weight_kg: null },
    warnings: [], matched_product_code: null, drawing, operations: { operations: [], sources: [], makes: [] },
  }
}

async function openPage(extra: Replies = {}) {
  const fetch = fakeFetch({
    '/api/cost/options': { body: OPTIONS },
    '/api/cost/parts': { body: { parts: PARTS } },
    '/api/cost/history': { body: { estimates: [] } },
    '/api/cost/operations': { body: { status: 'ok', parts: [], summary: { parts: 0, with_operations: 0, from_routing: 0, turning_centre_parts: 0, by_operation: [] } } },
    '/api/cost/drawing?part_id=1': { body: { ...VIEWS, from: 'step' } },
    '/api/cost/drawing?part_id=2': { body: { status: 'unavailable', from: null, reason: 'This part has no STEP file yet.', views: [] } },
    ...extra,
  })
  renderAt('/cost', <CostPage />)
  fireEvent.click(await screen.findByRole('radio', { name: /Single part/ }))
  await screen.findByLabelText('For SAP item (optional)')
  return fetch
}

async function uploadFile(name = 'bracket.step', forCode = '') {
  if (forCode) fireEvent.change(screen.getByLabelText('For SAP item (optional)'), { target: { value: forCode } })
  fireEvent.change(screen.getByTestId('step-file'), { target: { files: [new File(['ISO-10303-21;'], name)] } })
  return screen.findByRole('button', { name: 'View design' })
}

const dialog = () => screen.findByRole('dialog', { name: /^Design · / })
const tile = (label: string) => document.querySelector(`[data-tile="${label}"]`) as HTMLElement
const lastCamera = () => {
  const at = renderers[renderers.length - 1].cameraAt
  return at[at.length - 1]
}
const textOf = () => {
  const attrs = [...document.querySelectorAll('[aria-label], [title], [alt]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''} ${el.getAttribute('alt') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}

beforeEach(() => resetThree())
afterEach(() => vi.restoreAllMocks())

describe('Cost Estimator: View design (22-Dec)', () => {
  it('after an upload, "View design" sends the file again and shows the 3D model with its views and tiles', async () => {
    const fetch = await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: meshReply() } })
    const button = await uploadFile()
    expect(fetch.mock.calls.some(([url]) => String(url).startsWith('/api/cost/mesh'))).toBe(false) // only on a click
    fireEvent.click(button)
    const popup = await dialog()
    expect(popup).toHaveAccessibleName('Design · bracket.step')
    const sent = fetch.mock.calls.find(([url]) => url === '/api/cost/mesh')
    expect(sent?.[1]?.method).toBe('POST')
    expect(((sent?.[1]?.body as FormData).get('file') as File).name).toBe('bracket.step')

    await waitFor(() => expect(renderers).toHaveLength(1), { timeout: 5000 })
    const names = within(within(popup).getByRole('toolbar', { name: 'Views' })).getAllByRole('button').map((b) => b.textContent || b.getAttribute('aria-label'))
    expect(names).toEqual(['Front', 'Top', 'Side', '3D', 'Reset view', 'Show sizes', 'Cut view', 'Download image', 'Full screen: 3D model'])
    expect(within(popup).getByRole('button', { name: '3D' })).toHaveAttribute('aria-pressed', 'true')
    expect(tile('Size (L × W × H)')).toHaveTextContent('120 × 80 × 10 mm')
    expect(tile('Faces')).toHaveTextContent('9')
    expect(tile('Flat faces')).toHaveTextContent('7')
    expect(tile('Round faces')).toHaveTextContent('2')
    expect(screen.getByRole('img', { name: /^3D model of bracket\.step/ })).toBeInTheDocument()
    expect(controlsMade[0].autoRotate).toBe(false)
    expect(document.querySelector('[data-details]')).toBeNull() // "Details" closed by default
    fireEvent.click(within(popup).getByRole('button', { name: 'Details of the design view' }))
    expect(document.querySelector('[data-details]')).toHaveTextContent('Built from the STEP file')
  })

  it('the view buttons move the camera, Download saves a PNG and closing frees the renderer', async () => {
    await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: meshReply() } })
    fireEvent.click(await uploadFile())
    const popup = await dialog()
    await waitFor(() => expect(renderers).toHaveLength(1), { timeout: 5000 })
    const iso = lastCamera()
    expect(iso.x).toBeGreaterThan(0)
    expect(iso.y).toBeLessThan(0)
    expect(iso.z).toBeGreaterThan(0)

    fireEvent.click(within(popup).getByRole('button', { name: 'Top' }))
    expect(within(popup).getByRole('button', { name: 'Top' })).toHaveAttribute('aria-pressed', 'true')
    expect(Math.abs(lastCamera().x)).toBeLessThan(0.01)
    expect(lastCamera().z).toBeGreaterThan(0)
    fireEvent.click(within(popup).getByRole('button', { name: 'Front' }))
    expect(lastCamera().y).toBeLessThan(0)
    expect(Math.abs(lastCamera().z)).toBeLessThan(0.01)
    fireEvent.click(within(popup).getByRole('button', { name: 'Side' }))
    expect(lastCamera().x).toBeGreaterThan(0)
    fireEvent.click(within(popup).getByRole('button', { name: 'Reset view' }))
    expect(lastCamera()).toEqual(iso)
    expect(within(popup).getByRole('button', { name: '3D' })).toHaveAttribute('aria-pressed', 'true')

    const clicked: HTMLAnchorElement[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { clicked.push(this) })
    fireEvent.click(within(popup).getByRole('button', { name: 'Download image' }))
    expect(clicked).toHaveLength(1)
    expect(clicked[0].download).toBe('bracket.step-design-iso.png')
    expect(clicked[0].href).toMatch(/^data:image\/png/)
    const backgrounds = renderers[0].backgrounds
    expect(backgrounds[backgrounds.length - 2]).not.toBeNull() // drawn on paper for the PNG
    expect(backgrounds[backgrounds.length - 1]).toBeNull() // then see-through again

    fireEvent.click(within(popup).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(renderers[0].disposed).toBe(true)
    expect(controlsMade[0].disposed).toBe(true)
  })

  it('Esc closes the popup', async () => {
    await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: meshReply() } })
    fireEvent.click(await uploadFile())
    const popup = await dialog()
    expect(within(popup).getByRole('button', { name: 'Close' })).toHaveFocus()
    fireEvent.keyDown(popup, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('an upload for an SAP item sends that code with the file and names the popup by it', async () => {
    const fetch = await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: meshReply() } })
    fireEvent.click(await uploadFile('shaft.step', 'RM0002'))
    const popup = await dialog()
    expect(popup).toHaveAccessibleName('Design · RM0002')
    await screen.findByRole('img', { name: /^3D model of RM0002/ }, { timeout: 5000 })
    const sent = fetch.mock.calls.find(([url]) => url === '/api/cost/mesh')
    expect((sent?.[1]?.body as FormData).get('product_code')).toBe('RM0002')
    expect(fetch.mock.calls.some(([url]) => String(url).startsWith('/api/cost/mesh?part_id'))).toBe(false)
    expect(textOf()).not.toMatch(DATA_WORDS)
  })

  it('no 3D model: the 2D drawing is shown with the reason', async () => {
    await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: UNAVAILABLE } })
    fireEvent.click(await uploadFile())
    const popup = await dialog()
    expect(await within(popup).findByRole('status')).toHaveTextContent(
      '3D model unavailable - the STEP reader is not running right now. The 2D drawing is shown instead.')
    expect(within(popup).getAllByRole('img').map((img) => img.getAttribute('alt'))).toEqual(['Front view of bracket.step', '3D view of bracket.step'])
    expect(within(popup).queryByRole('toolbar')).toBeNull()
    expect(renderers).toHaveLength(0)
  })

  it('reader down for an upload without 2D views: "Design view unavailable" with the reason', async () => {
    await openPage({
      '/api/cost/step': { body: stepReply(NO_VIEWS) },
      '/api/cost/mesh': { status: 503, body: { ...UNAVAILABLE, detail: 'The STEP reader is not running right now.' } },
    })
    fireEvent.click(await uploadFile())
    const popup = await dialog()
    const box = await within(popup).findByRole('status')
    expect(box).toHaveTextContent('Design view unavailable - the STEP reader is not running right now')
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('no WebGL in the browser: the 2D drawing instead, with the reason', async () => {
    noWebGL.next = true
    await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: meshReply() } })
    fireEvent.click(await uploadFile())
    const popup = await dialog()
    expect(await within(popup).findByRole('status', {}, { timeout: 5000 })).toHaveTextContent(
      '3D is switched off in this browser. Restart the browser to turn it on.')
    expect(within(popup).getAllByRole('img')).toHaveLength(2)
    noWebGL.next = true
    fireEvent.click(within(popup).getByRole('button', { name: 'Try again' })) // still off
    expect(await within(popup).findByRole('button', { name: 'Try again' })).toBeInTheDocument()
    expect(renderers).toHaveLength(0)
    fireEvent.click(within(popup).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(renderers).toHaveLength(1))
    expect(within(popup).getByRole('img', { name: /^3D model of/ })).toBeInTheDocument()
    expect(within(popup).queryByRole('button', { name: 'Try again' })).toBeNull()
  })

  it('typed geometry (no file) has no "View design"', async () => {
    await openPage()
    fireEvent.click(screen.getByRole('button', { name: 'Type the geometry instead' }))
    const form = screen.getByRole('form', { name: 'Typed geometry' })
    fireEvent.change(within(form).getByLabelText('Volume (mm³)'), { target: { value: '1000' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Use this geometry' }))
    await waitFor(() => expect(document.querySelector('[data-drawing-unavailable]')).not.toBeNull())
    expect(screen.queryByRole('button', { name: 'View design' })).toBeNull()
  })
})

// 22-Dec (owner: "Front after Top looks the same, as if the button did nothing"): a view button turns the camera
// smoothly to its view (instant with less motion), the view's name in the drawing, an X / Y / Z sign that turns with it.
/** The browser allows motion (or not: reduce) and requestAnimationFrame runs by hand: frame(ms) runs the frames waiting. */
function handFrames(reduce = false) {
  vi.stubGlobal('matchMedia', (media: string) => ({ matches: reduce && media.includes('reduce'), media, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false }))
  const waiting = new Map<number, FrameRequestCallback>()
  let next = 1
  let now = 1000
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { waiting.set(next, callback); return next++ })
  vi.stubGlobal('cancelAnimationFrame', (id: number) => { waiting.delete(id) })
  const frame = (ms = 16) => act(() => {
    now += ms
    const due = [...waiting.values()]
    waiting.clear()
    due.forEach((callback) => callback(now))
  })
  return { frame, waiting: () => waiting.size }
}

const viewName = () => document.querySelector('[data-design-view-name]') as HTMLElement
const direction = (p: { x: number; y: number; z: number }) => {
  const length = Math.hypot(p.x, p.y, p.z)
  return { x: p.x / length, y: p.y / length, z: p.z / length }
}
const axisEnd = (axis: string) => {
  const line = document.querySelector(`[data-axis="${axis}"]`) as SVGLineElement
  return { x: Number(line.getAttribute('x2')) - 32, y: Number(line.getAttribute('y2')) - 32 }
}

async function openDesign() {
  await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: meshReply() } })
  fireEvent.click(await uploadFile('shaft.step', 'RM0002'))
  const popup = await dialog()
  await waitFor(() => expect(renderers).toHaveLength(1), { timeout: 5000 })
  return popup
}

describe('Cost Estimator: View design turns, view name and axis sign (22-Dec)', () => {
  it('the view name follows the buttons and is read out (aria-live)', async () => {
    const popup = await openDesign()
    expect(viewName()).toHaveTextContent('3D view')
    expect(viewName()).toHaveAttribute('aria-live', 'polite')
    for (const [button, name] of [['Top', 'Top view'], ['Front', 'Front view'], ['Side', 'Side view'], ['3D', '3D view']]) {
      fireEvent.click(within(popup).getByRole('button', { name: button }))
      expect(viewName()).toHaveTextContent(name)
    }
    fireEvent.click(within(popup).getByRole('button', { name: 'Top' }))
    fireEvent.click(within(popup).getByRole('button', { name: 'Reset view' }))
    expect(viewName()).toHaveTextContent('3D view')
    expect(textOf()).not.toMatch(DATA_WORDS)
  })

  it('with motion a button turns the camera over frames, without a roll, and ends exactly on the view', async () => {
    const popup = await openDesign()
    const iso = lastCamera()
    const frames = handFrames()
    const drawn = renderers[0].render.mock.calls.length
    fireEvent.click(within(popup).getByRole('button', { name: 'Front' }))
    expect(viewName()).toHaveTextContent('Front view')
    expect(renderers[0].render.mock.calls.length).toBe(drawn) // not there yet: the turn starts at the next frame
    expect(frames.waiting()).toBe(1)
    frames.frame(150)
    const mid = lastCamera()
    expect(mid).not.toEqual(iso)
    expect(mid.z).toBeGreaterThan(0.01) // on its way down from the 3D view
    expect(mid.z).toBeLessThan(iso.z)
    expect(mid.x).toBeGreaterThan(0.01)
    frames.frame(150)
    frames.frame(400)
    expect(frames.waiting()).toBe(0) // done: no more frames drawn
    const front = direction(lastCamera())
    expect(front.x).toBeCloseTo(0, 6)
    expect(front.y).toBeCloseTo(-1, 6)
    expect(front.z).toBeCloseTo(0, 6)

    // Front -> Top: straight up over the front (x stays 0 - the model does not roll or flip near the top)
    fireEvent.click(within(popup).getByRole('button', { name: 'Top' }))
    for (let i = 0; i < 40 && frames.waiting(); i++) {
      frames.frame(16)
      expect(Math.abs(lastCamera().x)).toBeLessThan(1e-6)
      expect(lastCamera().y).toBeLessThan(0)
    }
    expect(frames.waiting()).toBe(0)
    const top = direction(lastCamera())
    expect(top.z).toBeCloseTo(1, 6)
    expect(viewName()).toHaveTextContent('Top view')
  })

  it('with less motion asked for the camera jumps at once', async () => {
    const popup = await openDesign()
    const frames = handFrames(true)
    fireEvent.click(within(popup).getByRole('button', { name: 'Top' }))
    expect(frames.waiting()).toBe(0)
    expect(direction(lastCamera()).z).toBeCloseTo(1, 6)
    expect(viewName()).toHaveTextContent('Top view')
  })

  it('a drag stops a turn and shows "Free view"; a zoom keeps the view name', async () => {
    const popup = await openDesign()
    const frames = handFrames()
    fireEvent.click(within(popup).getByRole('button', { name: 'Front' }))
    frames.frame(16)
    frames.frame(600)
    expect(frames.waiting()).toBe(0)
    act(() => controlsMade[0].drag((camera) => { camera.position.y *= 0.9 })) // a zoom: same direction
    expect(viewName()).toHaveTextContent('Front view')

    fireEvent.click(within(popup).getByRole('button', { name: 'Side' }))
    frames.frame(120)
    expect(frames.waiting()).toBe(1)
    act(() => controlsMade[0].drag((camera) => { camera.position.z += 40 }))
    expect(frames.waiting()).toBe(0) // the turn stopped where it was
    const stopped = lastCamera()
    frames.frame(600)
    expect(lastCamera()).toEqual(stopped)
    expect(viewName()).toHaveTextContent('Free view')
    for (const name of ['Front', 'Top', 'Side', '3D']) {
      expect(within(popup).getByRole('button', { name })).toHaveAttribute('aria-pressed', 'false')
    }
    fireEvent.click(within(popup).getByRole('button', { name: 'Top' }))
    expect(viewName()).toHaveTextContent('Top view')
  })

  it('Download during a turn finishes the turn first', async () => {
    const popup = await openDesign()
    const frames = handFrames()
    fireEvent.click(within(popup).getByRole('button', { name: 'Top' }))
    frames.frame(16)
    const clicked: HTMLAnchorElement[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { clicked.push(this) })
    fireEvent.click(within(popup).getByRole('button', { name: 'Download image' }))
    expect(clicked[0].download).toBe('RM0002-design-top.png')
    expect(frames.waiting()).toBe(0)
    expect(direction(lastCamera()).z).toBeCloseTo(1, 6)
  })

  it('the X / Y / Z sign is drawn and turns with the camera', async () => {
    const popup = await openDesign()
    const sign = document.querySelector('[data-design-axes]') as SVGSVGElement
    expect(sign).not.toBeNull()
    expect(sign).toHaveAttribute('aria-hidden', 'true')
    expect([...sign.querySelectorAll('text')].map((t) => t.textContent)).toEqual(['X', 'Y', 'Z'])
    fireEvent.click(within(popup).getByRole('button', { name: 'Front' }))
    expect(axisEnd('x').x).toBeGreaterThan(15) // X to the right
    expect(axisEnd('z').y).toBeLessThan(-15) // Z up
    expect(Math.hypot(axisEnd('y').x, axisEnd('y').y)).toBeLessThan(1) // Y away from the viewer
    fireEvent.click(within(popup).getByRole('button', { name: 'Top' }))
    expect(axisEnd('x').x).toBeGreaterThan(15)
    expect(axisEnd('y').y).toBeLessThan(-15) // Y up on the screen
    expect(Math.hypot(axisEnd('z').x, axisEnd('z').y)).toBeLessThan(1) // Z towards the viewer
  })
})

describe('Cost Estimator: sizes and cut on a single part (28-Dec)', () => {
  const sizes = () => [...document.querySelectorAll('[data-model-sizes] g[visibility="visible"] text')].map((t) => t.textContent)

  it('Show sizes puts the three sizes on the model and Hide sizes takes them off', async () => {
    const popup = await openDesign()
    expect(sizes()).toEqual([])
    const near = lastCamera()
    fireEvent.click(within(popup).getByRole('button', { name: 'Show sizes' }))
    expect(sizes().sort()).toEqual(['10 mm', '120 mm', '80 mm'])
    expect(document.querySelector('[data-design-said]')).toHaveTextContent('Length 120 mm, width 80 mm, height 10 mm')
    expect(Math.hypot(lastCamera().x, lastCamera().y, lastCamera().z)).toBeGreaterThanOrEqual(Math.hypot(near.x, near.y, near.z))
    fireEvent.click(within(popup).getByRole('button', { name: 'Hide sizes' }))
    expect(sizes()).toEqual([])
    expect(lastCamera().x).toBeCloseTo(near.x, 6)
  })

  it('Cut view opens its controls; Reset view puts the depth back and leaves the cut on', async () => {
    const popup = await openDesign()
    expect(within(popup).queryByRole('slider')).toBeNull()
    fireEvent.click(within(popup).getByRole('button', { name: 'Cut view' }))
    const slider = within(popup).getByRole('slider', { name: 'Cut depth' })
    expect(slider).toHaveValue('50')
    const drawn = renderers[0].render.mock.calls.length
    fireEvent.change(slider, { target: { value: '80' } })
    expect(renderers[0].render.mock.calls.length).toBe(drawn + 1)
    fireEvent.click(within(popup).getByRole('button', { name: 'Reset view' }))
    expect(within(popup).getByRole('slider')).toHaveValue('50')
    fireEvent.click(within(popup).getByRole('button', { name: 'Cut view' }))
    expect(within(popup).queryByRole('slider')).toBeNull()
  })
})

describe('Cost Estimator: View design full screen (28-Dec)', () => {
  it('the model goes full screen and back on the same canvas; Escape closes the full screen, not the popup', async () => {
    await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: meshReply() } })
    fireEvent.click(await uploadFile())
    const popup = await dialog()
    await waitFor(() => expect(renderers).toHaveLength(1))
    const canvas = popup.querySelector('canvas')!
    const button = within(popup).getByRole('button', { name: 'Full screen: 3D model' })
    button.focus() // as a real click does
    fireEvent.click(button)
    const frame = screen.getByRole('dialog', { name: '3D model · bracket.step' })
    expect(frame).toContainElement(canvas)
    fireEvent.click(within(frame).getByRole('button', { name: 'Show sizes' }))
    fireEvent.keyDown(canvas, { key: 'Escape' })
    expect(screen.queryByRole('dialog', { name: /^3D model/ })).toBeNull()
    expect(within(await dialog()).getByRole('button', { name: 'Hide sizes' })).toBeInTheDocument()
    expect(button).toHaveFocus()
    expect(popup.querySelector('canvas')).toBe(canvas)
    expect(renderers).toHaveLength(1)
  })

  it('without a 3D model the small 2D views open full screen, and Escape comes back to the popup', async () => {
    await openPage({ '/api/cost/step': { body: stepReply(VIEWS) }, '/api/cost/mesh': { body: UNAVAILABLE } })
    fireEvent.click(await uploadFile())
    const popup = await dialog()
    fireEvent.click(await within(popup).findByRole('button', { name: 'Full screen: Front view' }))
    expect(screen.getByRole('dialog', { name: /^Front view · / })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Next: 3D view' }))
    const shown = screen.getByRole('dialog', { name: /^3D view · / })
    fireEvent.keyDown(shown, { key: 'Escape' })
    expect(screen.queryByRole('dialog', { name: /view · / })).toBeNull()
    expect(await dialog()).toBeInTheDocument()
  })
})
