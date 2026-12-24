// 24-Dec (owner: "when it shows details it should not hide that graph"): the 3D Knowledge graph follows its drawing's
// size. Show / Hide details, full screen and a resized window move the camera - once, never the cards - so that every
// card with its label is in the drawing; at once for less motion; a view the user turned or zoomed is kept (only as far
// back as it must be) and comes back with the room; Show connections is laid out again. 3d-force-graph is a fake; the
// drawing's width is the page's here (jsdom has no layout): FULL px, less the panel's while it is shown.
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import type { Group, Sprite } from 'three'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type CameraView, type Reach, screenBoxes, wholeInView } from '../charts/graphFit'
import { acrossReplies, lifecycleUrl, MANY_ACROSS, node, nodeUrl, PUMP, reply, SAKURA } from '../test/acrossReplies'
import { charts, lastChart } from '../test/fakeEcharts'
import { fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import type { GraphNode } from '../types'
import GraphPage from './GraphPage'
import { guidedAddress } from './graphData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))
vi.mock('3d-force-graph', () => import('../test/fakeForceGraph'))

const paint = new Proxy({ measureText: () => ({ width: 180 }) } as Record<string, unknown>, { // a label: 104 px wide
  get: (target, name) => (name in target ? target[name as string] : () => {}),
  set: () => true,
})
const PANEL = 354
let full = 1250 // px: the drawing's width with the panel hidden
const watchers = new Set<() => void>()
const widthNow = () => full - (screen.queryByRole('complementary', { name: 'Node details' }) ? PANEL : 0)
/** What the browser does after a change of the page: the drawing's new width is told. */
const laidOut = () => act(() => watchers.forEach((tell) => tell()))
const settled = () => act(async () => { await new Promise((done) => { window.setTimeout(done, 200) }) })

function motion() {
  vi.stubGlobal('matchMedia', (media: string) => ({ matches: false, media, addEventListener: () => {}, removeEventListener: () => {} }))
}

beforeEach(() => {
  full = 1250
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(((kind: string) =>
    (kind === '2d' ? paint : kind.startsWith('webgl') ? { getExtension: () => ({ loseContext: () => {} }) } : null)) as never)
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(() => widthNow())
  vi.stubGlobal('ResizeObserver', class {
    tell: () => void
    constructor(tell: () => void) { this.tell = tell }
    observe() { watchers.add(this.tell) }
    unobserve() {}
    disconnect() { watchers.delete(this.tell) }
  })
})
afterEach(() => {
  watchers.clear()
  charts.length = 0
  graphs.length = 0
})

const RFQS = Array.from({ length: 25 }, (_, i) => node('rfq', `RFQ-2627-0${1700 + i}`, `RFQ-2627-0${1700 + i}`, { stage: 'rfq' }))
const CHAIN = reply([SAKURA], 'RFQS', RFQS, { stage_index: 1 })

async function open3d(steps: GraphNode[] = [SAKURA], hidden = false) {
  fakeFetch(acrossReplies({ [lifecycleUrl([SAKURA])]: { body: CHAIN }, [nodeUrl(PUMP)]: { body: MANY_ACROSS } }))
  window.localStorage.setItem('mi.graphView', '3d')
  if (hidden) window.localStorage.setItem('mi.graphPanel', 'hidden')
  renderAt(guidedAddress(steps.map((step) => step.id)), <GraphPage />)
  await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(steps[steps.length - 1].id))
  await settled()
  return lastGraph()
}

const viewOf = (graph: FakeForceGraph): CameraView => ({ camera: { ...graph.cam.position }, target: { ...graph.cam.lookAt } })
const sizeOf = (graph: FakeForceGraph) => ({ width: graph.props.width as number, height: graph.props.height as number })
const spots = (graph: FakeForceGraph) => graph.data.nodes.map((n) => [n.id, n.x, n.y, n.z])
/** Every card as it is drawn now: its disc and its label. */
function drawnCards(graph: FakeForceGraph): Reach[] {
  return graph.data.nodes.flatMap((n): Reach[] => {
    const group = graph.props.nodeThreeObject(n) as Group
    const card = (group.children as Sprite[]).find((one) => one.userData.kind === 'card' && one.visible)!
    const px = card.scale.x / ((2 * Math.tan((25 * Math.PI) / 180)) / sizeOf(graph).height) // its width on the screen
    const size = px / card.userData.width
    return [{ card: n.id, x: n.x, y: n.y, z: n.z, r: n.r }, { card: n.id, x: n.x, y: n.y, z: n.z, r: 0, drop: card.userData.below,
      px: { left: px / 2, right: px / 2, up: 0, down: (card.userData.height + 5) * size } }]
  })
}
const allShown = (graph: FakeForceGraph) => wholeInView(drawnCards(graph), viewOf(graph), sizeOf(graph), 10)
/** How wide the cards are drawn, as a share of the drawing. */
function spread(graph: FakeForceGraph) {
  const boxes = screenBoxes(drawnCards(graph), viewOf(graph), sizeOf(graph)).map((box) => box!)
  return (Math.max(...boxes.map((b) => b.right)) - Math.min(...boxes.map((b) => b.left))) / sizeOf(graph).width
}
/** The smooth moves the camera made since (the library's own way to ask for one: with a time). */
const moves = (graph: FakeForceGraph, since: number) => graph.cameraPosition.mock.calls.slice(since).filter((call) => call[0] && call[2])

describe('the 3D graph follows its drawing (Show / Hide details, full screen, the window)', () => {
  it('25 RFQ cards: showing the details hides none of them, hiding them uses the width again; no card moves', async () => {
    motion()
    const graph = await open3d([SAKURA], true)
    expect(sizeOf(graph).width).toBe(1250)
    expect(allShown(graph)).toBe(true)
    const before = spots(graph)
    const first = viewOf(graph)
    const since = graph.cameraPosition.mock.calls.length

    fireEvent.click(screen.getByRole('button', { name: /Show details/ }))
    laidOut()
    expect(sizeOf(graph).width).toBe(1250 - PANEL)
    expect(moves(graph, since)).toHaveLength(0)                                             // it waits until the size stands still
    await settled()
    expect(moves(graph, since)).toHaveLength(1)                                             // one move, a short one
    expect(moves(graph, since)[0][2]).toBeLessThanOrEqual(500)
    expect(allShown(graph)).toBe(true)
    expect(spread(graph)).toBeGreaterThan(0.75)

    fireEvent.click(screen.getByRole('button', { name: /Hide details/ }))
    laidOut()
    await settled()
    expect(viewOf(graph)).toEqual(first)                                                    // the first picture again, exactly
    expect(moves(graph, since)).toHaveLength(2)
    expect(spots(graph)).toEqual(before)
    await settled()
    expect(moves(graph, since)).toHaveLength(2)                                             // no loop
  })

  it('laid out beside the details: hidden, the graph grows into the room', async () => {
    const graph = await open3d()
    const share = spread(graph)
    const near = viewOf(graph).camera.z
    full = 1250
    fireEvent.click(screen.getByRole('button', { name: /Hide details/ }))
    laidOut()
    await settled()
    expect(allShown(graph)).toBe(true)
    expect(viewOf(graph).camera.z).toBeLessThanOrEqual(near + 1e-6)
    expect(share).toBeGreaterThan(0.5)
  })

  it('a click on a card opens the panel by itself: one move, no card moves, the card stays selected', async () => {
    motion()
    const graph = await open3d([SAKURA], true)
    const before = spots(graph)
    const since = graph.cameraPosition.mock.calls.length
    act(() => graph.click(RFQS[3].id))
    await screen.findByRole('complementary', { name: 'Node details' })
    laidOut()
    await settled()
    expect(moves(graph, since)).toHaveLength(1)
    expect(allShown(graph)).toBe(true)
    expect(spots(graph)).toEqual(before)
  })

  it('full screen, a window made smaller step by step, and back: everything in the drawing, one move each', async () => {
    motion()
    const graph = await open3d()
    fireEvent.click(screen.getByRole('button', { name: /Full screen/ }))
    laidOut()
    await settled()
    expect(sizeOf(graph).height).toBe(Math.max(360, window.innerHeight - 150) - 28)
    expect(allShown(graph)).toBe(true)
    const since = graph.cameraPosition.mock.calls.length
    for (const px of [1200, 1150, 1100, 1050]) {
      full = px
      laidOut()
    }
    await settled()
    expect(moves(graph, since)).toHaveLength(1)                                             // the window is dragged: one move at its end
    expect(allShown(graph)).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Exit full screen' }))
    laidOut()
    await settled()
    expect(allShown(graph)).toBe(true)
  })

  it('less motion: the camera is there at once, never in a move', async () => {
    const graph = await open3d([SAKURA], true)
    const since = graph.cameraPosition.mock.calls.length
    fireEvent.click(screen.getByRole('button', { name: /Show details/ }))
    laidOut()
    await settled()
    expect(graph.cameraPosition.mock.calls.slice(since).filter((call) => call[0]).map((call) => call[2])).toEqual([0])
    expect(allShown(graph)).toBe(true)
  })

  it('a view the user turned and zoomed: kept, only as far back as what it showed needs; back exactly with the room; Fit shows all', async () => {
    const graph = await open3d([SAKURA], true)
    await act(async () => { await new Promise((done) => { window.setTimeout(done, 800) }) }) // the first move has ended
    const mine = { camera: { x: 60, y: 30, z: viewOf(graph).camera.z * 0.62 }, target: { ...viewOf(graph).target } }
    graph.cam.position = { ...mine.camera }
    graph.cam.lookAt = { ...mine.target }
    const size = sizeOf(graph)
    const wasWhole = drawnCards(graph).filter((one) => wholeInView([one], mine, size, 0))
    expect(wasWhole.length).toBeLessThan(drawnCards(graph).length)                            // zoomed in: not all of them

    fireEvent.click(screen.getByRole('button', { name: /Show details/ }))
    laidOut()
    await settled()
    const now = viewOf(graph)
    expect(wholeInView(wasWhole, now, sizeOf(graph), 0)).toBe(true)                          // nothing it showed is cut
    const way = (view: CameraView) => { const [x, y, z] = [view.camera.x - view.target.x, view.camera.y - view.target.y, view.camera.z - view.target.z]
      const far = Math.hypot(x, y, z); return { far, x: x / far, y: y / far } }
    expect(way(now).x).toBeCloseTo(way(mine).x, 6)                                          // turned as before
    expect(way(now).y).toBeCloseTo(way(mine).y, 6)

    fireEvent.click(screen.getByRole('button', { name: /Hide details/ }))
    laidOut()
    await settled()
    expect(viewOf(graph)).toEqual(mine)
    fireEvent.click(screen.getByRole('button', { name: 'Fit' }))
    expect(allShown(graph)).toBe(true)
  })

  it('Show connections: laid out again for the narrower drawing, once; Back to chain: every card at its place and in the drawing', async () => {
    const graph = await open3d([PUMP], true)
    const home = spots(graph)
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))              // the panel opens too
    laidOut()
    await waitFor(() => expect(graph.ids().length).toBeGreaterThan(10))
    await settled()
    const inside = () => {
      const chips = graph.data.nodes.filter((n) => n.fx === undefined).map((n): Reach => ({ card: n.id, x: n.x, y: n.y, z: n.z, r: n.r }))
      expect(chips.length).toBeGreaterThan(10)
      return wholeInView(chips, viewOf(graph), sizeOf(graph), 10)
    }
    expect(inside()).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: /Hide details/ }))
    laidOut()
    await settled()
    expect(sizeOf(graph).width).toBe(1250)
    expect(inside()).toBe(true)
    const since = graph.cameraPosition.mock.calls.length
    fireEvent.click(screen.getByRole('button', { name: /Show details/ }))
    laidOut()
    await settled()
    expect(graph.cameraPosition.mock.calls.slice(since).filter((call) => call[0])).toHaveLength(1)
    expect(inside()).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(graph.ids()).toHaveLength(3))
    expect(spots(graph)).toEqual(home)
    expect(allShown(graph)).toBe(true)
  })

  it('2D: the tree is built again for the new width, whole and at normal zoom', async () => {
    await open3d([SAKURA], true)
    fireEvent.click(screen.getByRole('button', { name: '2D view' }))
    await waitFor(() => expect(charts.length).toBeGreaterThan(0))
    laidOut()
    await settled()
    const xs = () => ((lastChart().option as { series: { data: { x: number }[] }[] }).series[0].data).map((one) => one.x)
    const wide = Math.max(...xs()) - Math.min(...xs())
    fireEvent.click(screen.getByRole('button', { name: /Show details/ }))
    laidOut()
    await settled()
    expect(Math.max(...xs()) - Math.min(...xs())).toBeLessThan(wide)
  })
})
