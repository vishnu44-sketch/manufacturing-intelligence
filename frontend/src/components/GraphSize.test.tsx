// 24-Dec (owner: "when it shows details it should not hide that graph"): the 3D Knowledge graph follows its drawing's
// size. Show / Hide details, full screen and a resized window lay the connections out again for the new width - once, when
// the size stands still - so that every card is in the drawing. 3d-force-graph is a fake; the drawing's width is the page's
// here (jsdom has no layout): FULL px, less the panel's while it is shown.
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import type { Group, Sprite } from 'three'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type CameraView, type Reach, wholeInView } from '../charts/graphFit'
import { acrossReplies, BUYERS, MANY_ACROSS, nodeUrl, PUMP } from '../test/acrossReplies'
import { JUNCTION } from '../charts/Graph3D'
import { charts, lastChart } from '../test/fakeEcharts'
import { fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import GraphPage from './GraphPage'
import { placeAddress } from './graphData'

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

async function open3d(hidden = false) {
  fakeFetch(acrossReplies({ [nodeUrl(PUMP)]: { body: MANY_ACROSS } }))
  window.localStorage.setItem('mi.graphView', '3d')
  if (hidden) window.localStorage.setItem('mi.graphPanel', 'hidden')
  renderAt(placeAddress(PUMP.id), <GraphPage />)
  await waitFor(() => expect(lastGraph()?.ids()).toContain(BUYERS[0].id))
  // the first picture stands still (a busy computer needs longer): nothing of it is counted later
  for (let calls = -1; calls !== lastGraph().cameraPosition.mock.calls.length;) {
    calls = lastGraph().cameraPosition.mock.calls.length
    await settled()
  }
  return lastGraph()
}

const viewOf = (graph: FakeForceGraph): CameraView => ({ camera: { ...graph.cam.position }, target: { ...graph.cam.lookAt } })
const sizeOf = (graph: FakeForceGraph) => ({ width: graph.props.width as number, height: graph.props.height as number })
const spots = (graph: FakeForceGraph) => graph.data.nodes.map((n) => [n.id, n.x, n.y, n.z])
/** Every connection as it is drawn now. */
function drawnCards(graph: FakeForceGraph): Reach[] {
  return graph.data.nodes.filter((n) => n.id !== PUMP.id && !n.id.startsWith(JUNCTION)).flatMap((n): Reach[] => {
    const group = graph.props.nodeThreeObject(n) as Group
    const card = (group?.children as Sprite[] | undefined)?.find((one) => one.userData.kind === 'card' && one.visible)
    if (!card) return [{ card: n.id, x: n.x, y: n.y, z: n.z, r: n.r }] // a connection: its chip (disc and words in one)
    const px = card.scale.x / ((2 * Math.tan((25 * Math.PI) / 180)) / sizeOf(graph).height) // its width on the screen
    const size = px / card.userData.width
    return [{ card: n.id, x: n.x, y: n.y, z: n.z, r: n.r }, { card: n.id, x: n.x, y: n.y, z: n.z, r: 0, drop: card.userData.below,
      px: { left: px / 2, right: px / 2, up: 0, down: (card.userData.height + 5) * size } }]
  })
}
const allShown = (graph: FakeForceGraph) => wholeInView(drawnCards(graph), viewOf(graph), sizeOf(graph), 10)
describe('the 3D graph follows its drawing (Show / Hide details, full screen, the window)', () => {
  it('showing the details hides no card, hiding them uses the width again: laid out for the width, once each', async () => {
    const graph = await open3d(true)
    expect(sizeOf(graph).width).toBe(1250)
    expect(allShown(graph)).toBe(true)
    const before = spots(graph)
    const since = graph.cameraPosition.mock.calls.length
    const placed = () => graph.cameraPosition.mock.calls.slice(since).filter((call) => call[0]).length
    fireEvent.click(screen.getByRole('button', { name: /Show details/ }))
    laidOut()
    expect(placed()).toBe(0)                                                                // it waits until the size stands still
    await settled()
    expect(sizeOf(graph).width).toBe(1250 - PANEL)
    expect(placed()).toBe(1)
    expect(allShown(graph)).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: /Hide details/ }))
    laidOut()
    await settled()
    expect(spots(graph)).toEqual(before)                                                    // the first picture again, exactly
    expect(placed()).toBe(2)
    expect(allShown(graph)).toBe(true)
    await settled()
    expect(placed()).toBe(2)                                                                // no loop
  })

  it('a click on a card opens the panel by itself: everything in the drawing, the card stays selected', async () => {
    const graph = await open3d(true)
    act(() => graph.click(BUYERS[3].id))
    await screen.findByRole('complementary', { name: 'Node details' })
    laidOut()
    await settled()
    expect(allShown(graph)).toBe(true)
    expect(screen.getByRole('region', { name: 'Card details' })).toHaveTextContent(BUYERS[3].label)
  })

  it('full screen, a window made smaller step by step, and back: everything in the drawing, laid out once at the end', async () => {
    const graph = await open3d()
    fireEvent.click(screen.getByRole('button', { name: /Full screen/ }))
    laidOut()
    await settled()
    expect(sizeOf(graph).height).toBeGreaterThanOrEqual(Math.max(360, window.innerHeight - 150) - 28)
    expect(allShown(graph)).toBe(true)
    const since = graph.cameraPosition.mock.calls.length
    for (const px of [1200, 1150, 1100, 1050]) {
      full = px
      laidOut()
    }
    await settled()
    expect(graph.cameraPosition.mock.calls.slice(since).filter((call) => call[0]).length).toBeLessThanOrEqual(1)
    expect(allShown(graph)).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Exit full screen' }))
    laidOut()
    await settled()
    expect(allShown(graph)).toBe(true)
  })

  it('less motion: the camera is there at once, never in a move', async () => {
    const graph = await open3d(true)
    const since = graph.cameraPosition.mock.calls.length
    fireEvent.click(screen.getByRole('button', { name: /Show details/ }))
    laidOut()
    await settled()
    expect(graph.cameraPosition.mock.calls.slice(since).filter((call) => call[0]).map((call) => call[2])).toEqual([0])
    expect(allShown(graph)).toBe(true)
  })

  it('a view the user turned and zoomed: Fit shows every card again', async () => {
    const graph = await open3d(true)
    graph.cam.position = { x: 60, y: 30, z: viewOf(graph).camera.z * 0.4 }
    expect(allShown(graph)).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Fit' }))
    expect(allShown(graph)).toBe(true)
  })

  it('2D: the tree is built again for the new width, whole and at normal zoom', async () => {
    await open3d(true)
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
