// 23-Dec: the full pump's 3D model with its parts (CostPumpStage.tsx, charts/MeshViewer.tsx, pumpScene.ts, pumpLayout.ts):
// the parts list opens and closes; a part is picked in the list or on the pump (a drag never picks), the others turn
// see-through, the arrow points at it; the same part, Show all and Escape bring the pump back; Open part and Back; the
// parts apart and together (smoothly, at once with less motion, never for separate files); no WebGL: links instead.
// 28-Dec: Show sizes, Show numbers, Show prices and Cut view, alone and together, and in the PNG; 3D switched off or stopped: Try again.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { type Group, Mesh, type MeshStandardMaterial, type PerspectiveCamera, type Scene, Vector3 } from 'three'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { LOST_MS } from '../charts/MeshViewer'
import { type Triple, pumpLayout } from '../charts/pumpLayout'
import type { CostPump, CostPumpModel } from '../costTypes'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { controlsMade, noWebGL, renderers, resetThree } from '../test/fakeThree'
import { PUMP, WHOLE, replies } from '../test/pumpReplies'
import { renderAt } from '../test/render'
import { PumpStage } from './CostPumpStage'
import { PRICE_LABELS } from '../test/priceWords'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('three', async (importOriginal) => ({
  ...(await importOriginal<typeof import('three')>()), WebGLRenderer: (await import('../test/fakeThree')).FakeWebGLRenderer,
}))
vi.mock('three/examples/jsm/controls/OrbitControls.js', () => import('../test/fakeThree'))

const DATA_WORDS = /\b(demo|simulated|simulation|synthetic|sample|generated|real data)\b/i

/** A box from corner to corner, its sides turned outwards. */
function box([x0, y0, z0]: Triple, [x1, y1, z1]: Triple) {
  return {
    vertices: [x0, y0, z0, x1, y0, z0, x1, y1, z0, x0, y1, z0, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1],
    indices: [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 2, 3, 7, 2, 7, 6, 1, 2, 6, 1, 6, 5, 3, 0, 4, 3, 4, 7],
  }
}
const at = (x: number, y = 0, z = 0) => [1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z]
// the shaft (1) runs through the casing (3); the two bearings (2) sit at its ends, one outside the casing
const MODEL: CostPumpModel = {
  status: 'ok', reason: '', meshes: [box([-100, -10, -10], [100, 10, 10]), box([-8, -30, -30], [8, 30, 30]), box([-40, -60, -60], [40, 60, 60])],
  placements: [{ part: 1, mesh: 0, matrix: at(0) }, { part: 2, mesh: 1, matrix: at(-20) }, { part: 2, mesh: 1, matrix: at(80) }, { part: 3, mesh: 2, matrix: at(-20) }],
}

async function openPump(extra: Replies = {}) {
  fakeFetch(replies({ '/api/cost/pumps/5': { body: WHOLE }, '/api/cost/pumps/5/model': { body: MODEL }, ...extra }))
  renderAt('/cost/pump/5/full/3d', <App />)
  await screen.findByRole('button', { name: 'Show parts' })
  await waitFor(() => expect(renderers).toHaveLength(1))
}
const openList = () => {
  fireEvent.click(screen.getByRole('button', { name: 'Show parts' }))
  return screen.getByRole('list', { name: 'Parts on the pump' })
}
const rowOf = (name: string) => within(screen.getByRole('list', { name: 'Parts on the pump' })).getByRole('button', { name: new RegExp(`^${name}`) })
const drawn = () => renderers[0].render.mock.calls.at(-1) as unknown as [Scene, PerspectiveCamera]
/** The pieces as drawn last: [shaft, bearing, bearing, casing] - faded or not, and where. */
const pieces = () => (drawn()[0].children[0] as Group).children.map((group) => {
  const mesh = group.children[0] as Mesh
  return { faded: (mesh.material as MeshStandardMaterial).transparent, x: group.position.x, group }
})
const faded = () => pieces().map((p) => p.faded)
/** Where a point of the pump (its own mm) is in the picture (640 x 380 here). */
function pixel(x: number, y: number, z: number, piece = 0) {
  const [scene, camera] = drawn()
  scene.updateMatrixWorld()
  const p = new Vector3(x, y, z).applyMatrix4(pieces()[piece].group.matrixWorld).project(camera)
  return { clientX: ((p.x + 1) / 2) * 640, clientY: ((1 - p.y) / 2) * 380 }
}
const canvas = () => screen.getByRole('img', { name: /^3D model of GX pump/ })
// jsdom's PointerEvent support differs: a MouseEvent with the pointer's fields is what the viewer reads
const point = (type: string, where: { clientX: number; clientY: number }, { button = 0, pointerId = 1, isPrimary = true } = {}) => act(() => {
  canvas().dispatchEvent(Object.assign(new MouseEvent(type, { bubbles: true, button, ...where }), { pointerId, isPrimary }))
})
const click = (where: { clientX: number; clientY: number }) => { point('pointerdown', where); point('pointerup', where) }
const picked = () => document.querySelector('[data-picked-part]')?.getAttribute('data-picked-part')
const callout = () => document.querySelector('[data-part-callout]') as HTMLElement
const said = () => document.querySelector('[data-pump-said]') as HTMLElement

function handFrames(reduce = false) {
  vi.stubGlobal('matchMedia', (media: string) => ({ matches: reduce && media.includes('reduce'), media, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false }))
  const waiting = new Map<number, FrameRequestCallback>()
  let [next, now] = [1, 1000]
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

beforeEach(() => resetThree())
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe('the full pump\'s parts in 3D', () => {
  it('the button at the edge opens and closes the parts list', async () => {
    await openPump()
    expect(screen.queryByRole('list', { name: 'Parts on the pump' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Show parts' })).toHaveAttribute('aria-expanded', 'false')
    const rows = within(openList()).getAllByRole('button')
    expect(rows.map((r) => r.textContent)).toEqual(['1Drive shaft× 1', '2Ball bearing× 2', '3Part 3× 1'])
    const toggle = screen.getByRole('button', { name: 'Hide parts' })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(document.getElementById(toggle.getAttribute('aria-controls')!)).not.toBeNull()
    fireEvent.click(toggle)
    expect(screen.queryByRole('list', { name: 'Parts on the pump' })).toBeNull()
    expect(document.body.textContent).not.toMatch(DATA_WORDS)
  })

  it('a part picked in the list keeps its colour, the others turn see-through, and its box and arrow show it', async () => {
    await openPump()
    openList()
    expect(faded()).toEqual([false, false, false, false])
    fireEvent.click(rowOf('Ball bearing'))
    expect(rowOf('Ball bearing')).toHaveAttribute('aria-pressed', 'true')
    expect(faded()).toEqual([true, false, false, true]) // both bearings
    expect(callout()).toHaveTextContent('Ball bearing × 2')
    expect(callout().style.visibility).toBe('visible')
    expect(said()).toHaveAttribute('role', 'status')
    expect(said()).toHaveTextContent('Ball bearing selected, 2 in one pump')
    const about = screen.getByRole('group', { name: 'Selected part: Ball bearing' })
    for (const text of ['Buy', '2 in one pump', 'INR 421.00 each', 'INR 842.00 in one pump']) expect(about).toHaveTextContent(text)
    expect(about).not.toHaveTextContent(PRICE_LABELS)
    expect(within(about).getByRole('link', { name: 'Open part' })).toHaveAttribute('href', '/cost/pump/5/parts/2')
    // another part, then the same one again: the whole pump
    fireEvent.click(rowOf('Drive shaft'))
    expect(faded()).toEqual([false, true, true, true])
    fireEvent.click(rowOf('Drive shaft'))
    expect(faded()).toEqual([false, false, false, false])
    expect(callout().style.visibility).toBe('hidden')
    expect(said()).toHaveTextContent('The whole pump is shown')
    expect(picked()).toBe('')
  })

  it('the arrow follows the part while the pump is turned', async () => {
    await openPump()
    openList()
    fireEvent.click(rowOf('Drive shaft'))
    const tip = () => document.querySelector('[data-part-leader] polygon')?.getAttribute('points')?.split(' ')[0].split(',').map(Number)
    const before = tip()!
    const [low, high] = [pixel(-100, 0, 0), pixel(100, 0, 0)]
    expect(before[0]).toBeGreaterThan(Math.min(low.clientX, high.clientX))
    expect(before[0]).toBeLessThan(Math.max(low.clientX, high.clientX))
    act(() => controlsMade[0].drag((camera) => {
      camera.position.x *= -0.5
      ;(camera as unknown as PerspectiveCamera).lookAt(0, 0, 0)
    }))
    expect(tip()).not.toEqual(before)
  })

  it('Show all and Escape bring the whole pump back', async () => {
    await openPump()
    openList()
    fireEvent.click(rowOf('Drive shaft'))
    fireEvent.click(screen.getByRole('button', { name: 'Show all' }))
    expect(faded()).toEqual([false, false, false, false])
    fireEvent.click(rowOf('Ball bearing'))
    fireEvent.keyDown(document.body, { key: 'Escape' }) // the focus is elsewhere
    expect(picked()).toBe('2')
    fireEvent.keyDown(rowOf('Ball bearing'), { key: 'Escape' })
    expect(picked()).toBe('')
  })

  it('a click on the pump picks the part there; the picked part wins over the see-through ones', async () => {
    await openPump()
    click(pixel(-20, -60, 0, 3)) // the casing's side, with the list closed
    expect(picked()).toBe('3')
    expect(faded()).toEqual([true, true, true, false])
    click(pixel(-20, -60, 0, 3))
    expect(picked()).toBe('')
    openList()
    fireEvent.click(rowOf('Drive shaft'))
    click(pixel(0, 0, 0)) // the shaft, seen through the casing
    expect(picked()).toBe('')
    fireEvent.click(rowOf('Drive shaft'))
    click({ clientX: 3, clientY: 377 }) // beside the pump
    expect(picked()).toBe('1')
  })

  it('a drag, the right button and a second finger pick nothing', async () => {
    await openPump()
    const from = pixel(-20, -60, 0, 3)
    point('pointerdown', from)
    point('pointermove', { clientX: from.clientX + 40, clientY: from.clientY })
    point('pointermove', from) // back where it started: still a drag
    point('pointerup', from)
    expect(picked()).toBe('')
    point('pointerdown', from, { button: 2 })
    point('pointerup', from, { button: 2 })
    expect(picked()).toBe('')
    point('pointerdown', from)
    point('pointerdown', from, { pointerId: 2, isPrimary: false })
    point('pointerup', from, { pointerId: 2, isPrimary: false })
    point('pointerup', from)
    expect(picked()).toBe('')
    point('pointerdown', from)
    point('pointerup', { clientX: from.clientX + 2, clientY: from.clientY + 1 }) // a hand that shakes a little
    expect(picked()).toBe('3')
  })

  it('Open part goes to the part and Back to the full pump', async () => {
    await openPump()
    openList()
    fireEvent.click(rowOf('Drive shaft'))
    const inPage: boolean[] = []
    controlsMade[0].dispose.mockImplementation(() => { inPage.push(controlsMade[0].domElement.isConnected) })
    fireEvent.click(screen.getByRole('link', { name: 'Open part' }))
    expect(window.location.pathname).toBe('/cost/pump/5/parts/1')
    expect(renderers[0].disposed).toBe(true)
    expect(inPage).toEqual([true]) // else three's key listener stays on the page and keeps the viewer in the memory
    expect(document.querySelector('canvas')).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: 'Back' }))
    await waitFor(() => expect(window.location.pathname).toBe('/cost/pump/5/full/3d'))
    expect(await screen.findByRole('button', { name: 'Show parts' })).toBeInTheDocument()
  })

  it('a part without a cost says so', async () => {
    await openPump({ '/api/cost/pumps/5': { body: PUMP } })
    openList()
    fireEvent.click(rowOf('Part 3'))
    expect(screen.getByRole('group', { name: 'Selected part: Part 3' })).toHaveTextContent('Not costed yet')
  })

  it('Separate parts moves the parts apart over frames, keeps the picked part, and Put together brings them back', async () => {
    await openPump()
    openList()
    fireEvent.click(rowOf('Drive shaft'))
    const home = pieces().map((p) => p.x)
    const near = renderers[0].cameraAt.at(-1)!
    const frames = handFrames()
    fireEvent.click(screen.getByRole('button', { name: 'Separate parts' }))
    expect(said()).toHaveTextContent('The parts are separated')
    frames.frame(300)
    frames.frame(300)
    const mid = pieces().map((p) => p.x)
    expect(mid).not.toEqual(home)
    frames.frame(600)
    expect(frames.waiting()).toBe(0) // nothing is drawn any more
    const apart = pieces().map((p) => p.x)
    expect(apart).not.toEqual(mid)
    expect(faded()).toEqual([false, true, true, true])
    expect(callout().style.visibility).toBe('visible')
    const far = renderers[0].cameraAt.at(-1)!
    expect(Math.hypot(far.x, far.y, far.z)).toBeGreaterThan(Math.hypot(near.x, near.y, near.z)) // all of it is seen
    fireEvent.click(screen.getByRole('button', { name: 'Put together' }))
    frames.frame(16)
    frames.frame(900)
    pieces().forEach((p, i) => expect(p.x).toBeCloseTo(home[i], 6))
  })

  it('a drag during the move leaves the camera to the user and the parts still arrive', async () => {
    await openPump()
    const frames = handFrames()
    fireEvent.click(screen.getByRole('button', { name: 'Separate parts' }))
    frames.frame(200)
    act(() => controlsMade[0].drag((camera) => { camera.position.z += 90 }))
    const user = renderers[0].cameraAt.at(-1)
    const mid = pieces().map((p) => p.x)
    frames.frame(200)
    frames.frame(900)
    expect(renderers[0].cameraAt.at(-1)).toEqual(user)
    expect(pieces().map((p) => p.x)).not.toEqual(mid)
    expect(frames.waiting()).toBe(0)
  })

  it('with less motion asked for the parts are apart at once', async () => {
    await openPump()
    const home = pieces().map((p) => p.x)
    const frames = handFrames(true)
    fireEvent.click(screen.getByRole('button', { name: 'Separate parts' }))
    expect(frames.waiting()).toBe(0)
    expect(pieces().map((p) => p.x)).not.toEqual(home)
  })

  it('a pump of separate files has no Separate parts, but its parts can be picked', async () => {
    await openPump({ '/api/cost/pumps/5': { body: { ...WHOLE, source: 'files' } } })
    expect(screen.queryByRole('button', { name: 'Separate parts' })).toBeNull()
    expect(document.querySelector('[data-side-by-side]')).not.toBeNull()
    openList()
    fireEvent.click(rowOf('Drive shaft'))
    expect(faded()).toEqual([false, true, true, true])
  })

  it('without WebGL, or without a model, the parts are links', async () => {
    noWebGL.next = true
    fakeFetch(replies({ '/api/cost/pumps/5/model': { body: MODEL } }))
    renderAt('/cost/pump/5/full/3d', <App />)
    const names = await screen.findByRole('list', { name: 'The parts by colour' })
    expect(screen.getByText('3D is switched off in this browser. Restart the browser to turn it on.')).toBeInTheDocument()
    expect(within(names).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual([1, 2, 3].map((n) => `/cost/pump/5/parts/${n}`))
    expect(screen.queryByRole('button', { name: 'Show parts' })).toBeNull()
    noWebGL.next = true
    fireEvent.click(screen.getByRole('button', { name: 'Try again' })) // still off
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(renderers).toHaveLength(1))
    expect(screen.getByRole('button', { name: 'Show parts' })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'The parts by colour' })).toBeNull()
  })

  it('graphics that stop: a short stop comes back by itself, a longer one shows the message with Try again', async () => {
    await openPump()
    vi.useFakeTimers()
    try {
      const send = (type: string, ms: number) => act(() => { renderers[0].domElement.dispatchEvent(new Event(type)); vi.advanceTimersByTime(ms) })
      send('webglcontextlost', LOST_MS - 100)
      send('webglcontextrestored', LOST_MS * 2)
      expect(screen.queryByText('The 3D picture stopped.')).toBeNull()
      send('webglcontextlost', LOST_MS)
    } finally {
      vi.useRealTimers()
    }
    expect(screen.getByText('The 3D picture stopped.')).toBeInTheDocument()
    expect(renderers[0].disposed).toBe(true)
    expect(screen.getByRole('list', { name: 'The parts by colour' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(renderers).toHaveLength(2))
    expect(screen.queryByText('The 3D picture stopped.')).toBeNull()
  })

  it('a model that cannot be read leaves the links too', async () => {
    fakeFetch(replies({ '/api/cost/pumps/5/model': { status: 500, body: {} } }))
    renderAt('/cost/pump/5/full/3d', <App />)
    expect(within(await screen.findByRole('list', { name: 'The parts by colour' })).getAllByRole('link')).toHaveLength(3)
  })
})

describe('sizes, numbers and the cut on the pump (28-Dec)', () => {
  const SIZED: Replies = { '/api/cost/pumps/5': { body: { ...WHOLE, size_mm: [200, 120, 120] } } }
  const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
  const sizes = () => [...document.querySelectorAll('[data-model-sizes] g[visibility="visible"] text')].map((t) => t.textContent)
  const circles = () => [...document.querySelectorAll<HTMLElement>('[data-part-number]')].filter((b) => !b.hidden && !b.closest('[hidden]')).map((b) => b.dataset.partNumber)
  const settled = () => act(() => new Promise((r) => setTimeout(r, 220)))
  const planes = () => (drawn()[0].children[0] as Group).children.map((g) => ((g.children[0] as Mesh).material as MeshStandardMaterial).clippingPlanes?.[0])

  it('all are off at first; the sizes are the pump\'s, hidden and disabled while the parts are apart', async () => {
    await openPump(SIZED)
    expect([sizes(), circles(), planes().filter(Boolean)]).toEqual([[], [], []])
    press('Show sizes')
    expect(sizes().sort()).toEqual(['120 mm', '120 mm', '200 mm'])
    expect(said()).toHaveTextContent('Length 200 mm, width 120 mm, height 120 mm')
    press('Separate parts')
    expect(sizes()).toEqual([])
    expect(screen.getByRole('button', { name: 'Show sizes' })).toBeDisabled()
    press('Put together')
    expect(sizes()).toHaveLength(3)
    expect(screen.getByRole('button', { name: 'Hide sizes' })).toBeEnabled()
  })

  it('no sizes for a pump of separate files, or when the known size is not the model\'s', async () => {
    await openPump({ '/api/cost/pumps/5': { body: { ...WHOLE, source: 'files', size_mm: [200, 120, 120] } } })
    expect(screen.queryByRole('button', { name: 'Show sizes' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Show numbers' })).toBeInTheDocument()
  })

  it('a number picks its part and is the number in the list; numbers stay while the parts are apart', async () => {
    await openPump(SIZED)
    press('Show numbers')
    expect(circles()).toEqual(['1', '2', '3'])
    fireEvent.click(screen.getByRole('button', { name: 'Part 2: Ball bearing' }))
    expect(picked()).toBe('2')
    expect(faded()).toEqual([true, false, false, true])
    openList()
    expect(rowOf('Ball bearing').querySelector('[data-dot]')).toHaveTextContent('2')
    fireEvent.click(screen.getByRole('button', { name: 'Part 2: Ball bearing' }))
    expect(picked()).toBe('')
    press('Separate parts')
    expect(circles()).toEqual(['1', '2', '3'])
    press('Hide numbers')
    expect(circles()).toEqual([])
  })

  const labels = () => [...document.querySelectorAll<HTMLElement>('[data-part-number]')].filter((b) => !b.hidden && !b.closest('[hidden]')).map((b) => b.textContent)

  it('Show prices: number and price in one label, also without Show numbers; Hide numbers hides both', async () => {
    await openPump({ '/api/cost/pumps/5': { body: { ...WHOLE, parts: WHOLE.parts.map((p) => (p.seq === 3 ? { ...p, unit_cost: null, line_cost: null } : p)) } } })
    const toggle = screen.getByRole('button', { name: 'Show prices' })
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(toggle)
    expect(screen.getByRole('button', { name: 'Hide prices' })).toHaveAttribute('aria-pressed', 'true')
    expect(labels()).toEqual([expect.stringMatching(/^1 · INR [\d,]+$/), '2 · INR 842', '3 · not costed'])
    fireEvent.click(screen.getByRole('button', { name: 'Part 2: Ball bearing, INR 842' }))
    expect(picked()).toBe('2')
    press('Hide prices')
    expect(labels()).toEqual([])
    press('Show numbers')
    expect(labels()).toEqual(['1', '2', '3'])
    press('Show prices')
    press('Hide prices')
    expect(labels()).toEqual(['1', '2', '3'])
    press('Show prices')
    press('Hide numbers')
    expect(labels()).toEqual([])
    expect(screen.getByRole('button', { name: 'Show prices' })).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(DATA_WORDS)
  })

  it('a tried price changes the label on the same canvas, with the camera where it was', async () => {
    const layout = pumpLayout(MODEL)!
    const pump = WHOLE as CostPump
    let change: (next: CostPump) => void = () => {}
    const Page = () => {
      const [now, setNow] = useState(pump)
      change = setNow
      return <PumpStage pump={now} layout={layout} onError={() => {}} />
    }
    renderAt('/cost/pump/5/full/3d', <Page />)
    await waitFor(() => expect(renderers).toHaveLength(1))
    press('Show prices')
    act(() => controlsMade[0].drag((camera) => { camera.position.z += 60 }))
    const camera = drawn()[1].position.toArray()
    act(() => change({ ...pump, parts: pump.parts.map((p) => (p.seq === 2 ? { ...p, unit_cost: 350, line_cost: 700, trial: true } : p)) }))
    expect(labels()[1]).toBe('2 · INR 700 trial')
    expect(document.querySelector('[data-part-number="2"]')).toHaveAttribute('data-trial', 'yes')
    expect(renderers).toHaveLength(1)
    expect(renderers[0].disposed).toBe(false)
    expect(drawn()[1].position.toArray()).toEqual(camera)
    act(() => change(pump))
    expect(labels()[1]).toBe('2 · INR 842')
  })

  it('the cut: a part cut away has no number, no arrow and no click, and its box says so', async () => {
    await openPump(SIZED)
    press('Show numbers')
    press('Cut view')
    expect(planes().every(Boolean)).toBe(true)
    press('Side cut')
    fireEvent.change(screen.getByRole('slider', { name: 'Cut depth' }), { target: { value: '100' } }) // only the shaft's far end is left
    await settled()
    expect(circles()).toEqual(['1'])
    click(pixel(-20, -60, 0, 3)) // where the casing was
    expect(picked()).toBe('')
    openList()
    fireEvent.click(rowOf('Ball bearing'))
    expect(callout().style.visibility).toBe('hidden')
    expect(document.querySelector('[data-cut-away]')).toHaveTextContent('Cut away in the picture')
    fireEvent.click(rowOf('Drive shaft'))
    expect(callout().style.visibility).toBe('visible')
    expect(document.querySelector('[data-cut-away]')).toBeNull()
  })

  it('Reset view puts the cut back to its start and leaves it on; off again nothing is cut', async () => {
    await openPump(SIZED)
    press('Cut view')
    press('Side cut')
    fireEvent.change(screen.getByRole('slider', { name: 'Cut depth' }), { target: { value: '100' } })
    press('Reset view')
    expect(screen.getByRole('slider')).toHaveValue('50')
    expect(screen.getByRole('button', { name: 'Front cut' })).toHaveAttribute('aria-pressed', 'true')
    press('Cut view')
    expect(planes().filter(Boolean)).toEqual([])
    expect(document.body.textContent).not.toMatch(DATA_WORDS)
  })

  it('Download image has the sizes and the numbers painted on the model', async () => {
    await openPump(SIZED)
    press('Show sizes')
    press('Show numbers')
    const ctx = new Proxy({ drawImage: vi.fn(), fillText: vi.fn() } as Record<string, unknown>, { get: (o, k) => o[k as string] ?? (() => {}), set: () => true })
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(ctx as never)
    const url = vi.spyOn(HTMLCanvasElement.prototype, 'toDataURL').mockReturnValue('data:image/png;base64,QUxM')
    const saved: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.href) })
    press('Download image')
    expect(ctx.drawImage).toHaveBeenCalledWith(renderers[0].domElement, 0, 0)
    expect((ctx.fillText as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0]).sort()).toEqual(['1', '120 mm', '120 mm', '2', '200 mm', '3'])
    expect(url).toHaveBeenCalledTimes(1)
    expect(saved).toEqual(['data:image/png;base64,QUxM'])
  })
})

describe('full screen (28-Dec)', () => {
  it('keeps the canvas, the picked part, the cut and the camera; every button works in it; Escape leaves it first', async () => {
    await openPump({ '/api/cost/pumps/5': { body: { ...WHOLE, size_mm: [200, 120, 120] } } })
    fireEvent.click(within(openList()).getByRole('button', { name: /^Ball bearing/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Front' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cut view' }))
    const before = canvas()
    const camera = drawn()[1].position.toArray()
    const button = screen.getByRole('button', { name: 'Full screen: 3D model' })
    button.focus() // as a real click does
    fireEvent.click(button)
    const frame = screen.getByRole('dialog', { name: '3D model · GX pump' })
    expect(within(frame).getByRole('img', { name: /^3D model of GX pump/ })).toBe(before)
    expect(renderers).toHaveLength(1)
    expect(drawn()[1].position.toArray()).toEqual(camera)
    expect(picked()).toBe('2')
    expect(within(frame).getByRole('button', { name: 'Cut view' })).toHaveAttribute('aria-pressed', 'true')
    for (const name of ['Show sizes', 'Show numbers', 'Separate parts']) fireEvent.click(within(frame).getByRole('button', { name }))
    for (const name of ['Front', 'Top', 'Side', '3D', 'Reset view', 'Hide numbers', 'Put together', 'Hide parts', 'Download image']) {
      expect(within(frame).getByRole('button', { name })).toBeEnabled()
    }
    fireEvent.keyDown(before, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(picked()).toBe('2') // the page's own Escape did not run
    expect(button).toHaveFocus()
    expect(canvas()).toBe(before)
    expect(renderers).toHaveLength(1)
    expect(renderers[0].disposed).toBe(false)
    fireEvent.keyDown(before, { key: 'Escape' })
    expect(picked()).toBe('')
  })
})

describe('a click on a price label (28-Dec)', () => {
  const label = (n: number) => document.querySelector<HTMLElement>(`[data-part-number="${n}"]`)!
  const field = () => screen.queryByLabelText(/^Trial/)

  it.each([['on the page', false], ['in full screen', true]])('%s it picks the part and puts the cursor in its field, on the same canvas and camera', async (_, full) => {
    await openPump()
    if (full) fireEvent.click(screen.getByRole('button', { name: 'Full screen: 3D model' }))
    fireEvent.click(screen.getByRole('button', { name: 'Show prices' }))
    const camera = drawn()[1].position.toArray()
    fireEvent.click(label(2))
    expect(picked()).toBe('2')
    expect(field()).toHaveFocus()
    expect(field()).toHaveValue(421)
    fireEvent.change(field()!, { target: { value: '400' } })
    screen.getByRole('button', { name: 'Hide prices' }).focus()
    fireEvent.click(label(2)) // again: still picked, the typed price stays
    expect(picked()).toBe('2')
    expect(field()).toHaveFocus()
    expect(field()).toHaveValue(400)
    fireEvent.click(label(1))
    expect(field()).toHaveAccessibleName('Trial material price (INR/kg)')
    expect(field()).toHaveFocus()
    expect(drawn()[1].position.toArray()).toEqual(camera)
    expect(renderers).toHaveLength(1)
  })

  it('a plain number, a row of the list and a part that cannot have a trial price are only picked', async () => {
    await openPump({ '/api/cost/pumps/5': { body: PUMP } })
    fireEvent.click(screen.getByRole('button', { name: 'Show prices' }))
    fireEvent.click(label(3)) // no Make or Buy yet
    expect(picked()).toBe('3')
    expect(field()).toBeNull()
    fireEvent.click(label(3))
    expect(picked()).toBe('')
    fireEvent.click(label(2))
    expect(field()).not.toBeNull()
    fireEvent.click(within(openList()).getByRole('button', { name: /^Drive shaft/ }))
    expect(field()).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Hide prices' }))
    fireEvent.click(screen.getByRole('button', { name: 'Show numbers' }))
    fireEvent.click(label(2))
    expect(picked()).toBe('2')
    expect(field()).toBeNull()
  })

  it('Escape closes the field first, then leaves full screen, then shows the whole pump', async () => {
    await openPump()
    const button = screen.getByRole('button', { name: 'Full screen: 3D model' })
    button.focus()
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('button', { name: 'Show prices' }))
    fireEvent.click(label(2))
    fireEvent.keyDown(field()!, { key: 'Escape' })
    expect(field()).toBeNull()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try a price' })).toHaveFocus()
    fireEvent.click(label(2))
    fireEvent.keyDown(canvas(), { key: 'Escape' }) // the cursor is elsewhere
    expect(field()).toBeNull()
    expect(picked()).toBe('2')
    fireEvent.keyDown(canvas(), { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    await waitFor(() => expect(button).toHaveFocus())
    fireEvent.click(label(2)) // the same on the page
    fireEvent.keyDown(canvas(), { key: 'Escape' })
    expect([field(), picked()]).toEqual([null, '2'])
    fireEvent.keyDown(canvas(), { key: 'Escape' })
    expect(picked()).toBe('')
  })

  it('the labels keep off what lies over the picture: the total while the list is hidden, and the field', async () => {
    await openPump()
    // jsdom has no layout: the picture is 640 x 380, the total covers its lower right half while it is in it
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const corner = this.dataset.fullTotal === 'box' && !document.querySelector('[data-pick]')
      return corner ? new DOMRect(330, 100, 310, 280) : this.querySelector('canvas') ? new DOMRect(0, 0, 640, 380) : new DOMRect(0, 0, 0, 0)
    })
    fireEvent.click(screen.getByRole('button', { name: 'Show prices' }))
    const inCorner = () => [...document.querySelectorAll<HTMLElement>('[data-part-number]')].filter((b) => !b.hidden).filter((b) => {
      const [x, y] = b.style.transform.match(/-?[\d.]+/g)!.map(Number)
      return x + parseFloat(b.style.width) > 330 && y + parseFloat(b.style.height) > 100
    }).length
    openList()
    fireEvent.click(screen.getByRole('button', { name: 'Full screen: 3D model' }))
    expect(inCorner()).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'Hide parts' }))
    expect(inCorner()).toBe(0)
  })
})

describe('where the parts go when they are taken apart', () => {
  // along an axis: a cover, a casing, a motor, and four screws through the cover with their heads outside; a foot bolt
  const turn = (v: Triple, up: boolean): Triple => (up ? [v[1], v[2], v[0]] : v)
  const model = (up: boolean): CostPumpModel => {
    const cube = (a: Triple, b: Triple) => box(turn(a, up), turn(b, up))
    const head = cube([-30, -8, -8], [-20, 8, 8])
    const shank = cube([-20, -4, -4], [20, 4, 4])
    const screw = { vertices: [...head.vertices, ...shank.vertices], indices: [...head.indices, ...shank.indices.map((i) => i + 8)] }
    const place = (x: number, y: number, z: number) => at(...turn([x, y, z], up))
    return {
      status: 'ok', reason: '',
      meshes: [cube([-10, -100, -100], [10, 100, 100]), cube([-60, -100, -100], [60, 100, 100]), cube([-150, -90, -90], [150, 90, 90]), screw, cube([-8, -8, -25], [8, 8, 25])],
      placements: [
        { part: 1, mesh: 0, matrix: place(-70, 0, 0) }, { part: 2, mesh: 1, matrix: place(0, 0, 0) }, { part: 3, mesh: 2, matrix: place(210, 0, 0) },
        ...[[80, 80], [80, -80], [-80, 80], [-80, -80]].map(([y, z]) => ({ part: 4, mesh: 3, matrix: place(-60, y, z) })),
        { part: 5, mesh: 4, matrix: place(200, 0, -115) },
      ],
    }
  }

  it.each([['horizontal', false, 0], ['vertical', true, 2]] as const)('finds the axis of a %s pump and lays its parts along it', (_, up, axis) => {
    const layout = pumpLayout(model(up))!
    expect(layout.axis).toBe(axis)
    const spans = layout.pieces.map((p) => [p.box.min[axis] + p.apart[axis], p.box.max[axis] + p.apart[axis]])
    const [cover, casing, motor, ...rest] = spans
    const screws = rest.slice(0, 4)
    expect(cover[1]).toBeLessThan(casing[0])
    expect(casing[1]).toBeLessThan(motor[0])
    for (const s of screws) {
      expect(s).toEqual(screws[0]) // the ring stays together
      expect(s[1]).toBeLessThan(cover[0]) // out of the cover, on the side of the heads
    }
    // the foot bolt goes with the motor and away from it
    expect(layout.pieces[7].apart[axis]).toBe(layout.pieces[2].apart[axis])
    expect(layout.pieces[7].apart.filter((v, k) => k !== axis && v !== 0)).toHaveLength(1)
    expect(layout.apartSize[axis]).toBeGreaterThan(layout.size[axis])
  })
})
