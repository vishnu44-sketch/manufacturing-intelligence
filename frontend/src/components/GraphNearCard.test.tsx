// 24-Dec: the button at a card of the Knowledge graph's 3D picture (Graph3D `beside`, placed by charts/besideCard.ts). 28-Dec
// (owner: "remove Show connections here, it comes only from the center"): it stands under the middle card only. It follows the card and
// never fills the page assistant's question.
// 3d-force-graph and ECharts are fakes; the fetch answers from test/acrossReplies.ts.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { besidePlace } from '../charts/besideCard'
import { askOfClick } from '../pageHelpClick'
import { MANY_ACROSS, PUMP, PUMP_SINGLES, TROCHOID, SAKURA, acrossReplies, nodeUrl } from '../test/acrossReplies'
import { charts } from '../test/fakeEcharts'
import { fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import GraphPage from './GraphPage'
import { placeAddress, viewAddress } from './graphData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))
vi.mock('3d-force-graph', () => import('../test/fakeForceGraph'))

const paint = new Proxy({ measureText: () => ({ width: 60 }) } as Record<string, unknown>, {
  get: (target, name) => (name in target ? target[name as string] : () => {}),
  set: () => true,
})

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(((kind: string) =>
    (kind === '2d' ? paint : kind.startsWith('webgl') ? { getExtension: () => ({ loseContext: () => {} }) } : null)) as never)
})
afterEach(() => {
  charts.length = 0
  graphs.length = 0
  window.localStorage.clear()
})

/** The pump with a customer, a category and a page: a card each. */
const singles = () => acrossReplies({ [nodeUrl(PUMP)]: { body: PUMP_SINGLES } })
const panel = () => screen.getByRole('complementary', { name: 'Node details' })
const asked = (fetch: ReturnType<typeof fakeFetch>, url: string) => fetch.mock.calls.filter(([u]) => String(u) === url).length
/** The box in the picture that holds the button beside a card (null: none), and its button. */
const besideBox = () => document.querySelector<HTMLElement>('.graph3d-beside')
/** The library draws a frame (the camera or a card moved). */
const draw = (graph: FakeForceGraph) => act(() => { (graph.stage as unknown as { onBeforeRender: () => void }).onBeforeRender() })
/** Puts a card somewhere in the picture (the fake's screen is the graph's own x and y). */
const moveTo = (graph: FakeForceGraph, id: string, x: number, y: number) => Object.assign(graph.node(id), { x, y, z: 0 })

describe('where the button stands beside a card (besideCard)', () => {
  const area = { left: 0, right: 800, top: 0, bottom: 500 }
  const size = { width: 140, height: 28 }
  const disc = (x: number, y: number, r = 20) => ({ left: x - r, right: x + r, top: y - r, bottom: y + r })
  const label = (x: number, y: number, r = 20) => ({ left: x - 70, right: x + 70, top: y + r + 5, bottom: y + r + 45 })
  const boxAt = (at: { x: number; y: number }) => ({ left: at.x, right: at.x + size.width, top: at.y, bottom: at.y + size.height })
  const covers = (a: ReturnType<typeof boxAt>, b: ReturnType<typeof boxAt>) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom

  it('right of the disc at its height, clear of the disc and of the label under it', () => {
    const place = besidePlace(disc(400, 250), [disc(400, 250), label(400, 250)], size, area)!
    expect(place.side).toBe('right')
    expect(place.x).toBe(428)                                   // the disc's right edge and the gap
    expect(place.y + size.height / 2).toBe(250)                 // at the disc's height
    expect(covers(boxAt(place), label(400, 250))).toBe(false)
  })

  it('near the right edge it stands left of the card; near a corner still whole in the picture', () => {
    const place = besidePlace(disc(760, 250), [disc(760, 250), label(760, 250)], size, area)!
    expect(place.side).toBe('left')
    expect(place.x + size.width).toBe(732)
    const corner = besidePlace(disc(790, 8), [disc(790, 8), label(790, 8)], size, area)!
    const box = boxAt(corner)
    expect(box.left >= 0 && box.right <= 800 && box.top >= 0 && box.bottom <= 500).toBe(true)
    expect(covers(box, disc(790, 8)) || covers(box, label(790, 8))).toBe(false)
  })

  it('another card on its right: the other side; both sides taken: over the card; no room at all: none', () => {
    const mine = [disc(400, 250), label(400, 250)]
    expect(besidePlace(mine[0], mine, size, area, [disc(480, 250)])!.side).toBe('left')
    expect(besidePlace(mine[0], mine, size, area, [disc(480, 250), disc(320, 250)])!.side).toBe('above')
    // every place covers something: the first one inside the picture is kept (the button is never dropped for that)
    expect(besidePlace(mine[0], mine, size, area, [{ left: 0, right: 800, top: 0, bottom: 500 }])!.side).toBe('right')
    expect(besidePlace(disc(60, 20), [disc(60, 20)], size, { left: 0, right: 120, top: 0, bottom: 30 })).toBeNull()
  })
})

describe('Show connections under the middle card', () => {
  const inside = viewAddress(PUMP.id, [SAKURA.id])
  const narrowed = `${nodeUrl(PUMP)}&only=${encodeURIComponent(SAKURA.id)}`
  const NAME = `Show connections of ${PUMP.label}`
  async function openInside(hidden = false) {
    const { id, type, type_name, key, label } = SAKURA
    const fetch = fakeFetch(acrossReplies({ [nodeUrl(PUMP)]: { body: MANY_ACROSS }, [narrowed]: { body: { ...PUMP_SINGLES, only: [{ id, type, type_name, key, label }] } } }))
    window.localStorage.setItem('mi.graphView', '3d')
    if (hidden) window.localStorage.setItem('mi.graphPanel', 'hidden')
    renderAt(inside, <GraphPage />)
    await waitFor(() => expect(lastGraph()?.ids()).toContain(SAKURA.id))
    moveTo(lastGraph(), PUMP.id, 300, 200)
    draw(lastGraph())
    return fetch
  }

  it('a card beside the middle one: only Go inside, in its details', async () => {
    fakeFetch(singles())
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(placeAddress(PUMP.id), <GraphPage />)
    await waitFor(() => expect(lastGraph()?.ids()).toContain(SAKURA.id))
    act(() => lastGraph().click(SAKURA.id))
    await within(panel()).findByRole('button', { name: `Go inside ${SAKURA.label}` })
    expect(screen.queryByRole('button', { name: /Show connections/, hidden: true })).toBeNull()
    expect(besideBox()).toBeNull()
  })

  it('inside a path: under the middle card and beside the title, never at a card clicked; it follows its card', async () => {
    await openInside()
    const graph = lastGraph()
    const near = () => [...document.querySelectorAll('[data-near]')].map((one) => one.getAttribute('data-near'))
    expect(near()).toEqual(['header', 'card'])
    act(() => graph.click(TROCHOID.id))
    await within(panel()).findByRole('button', { name: `Go inside ${TROCHOID.label}` })
    expect(near()).toEqual(['header', 'card'])
    expect(document.querySelectorAll('.graph3d-beside')).toHaveLength(1)
    expect(besideBox()).toHaveAttribute('data-beside', PUMP.id)
    const first = besideBox()!.style.transform
    expect(first).toMatch(/^translate\(\d+px, \d+px\)$/)
    moveTo(graph, PUMP.id, 420, 260)
    draw(graph)
    expect(besideBox()!.style.transform).not.toBe(first)
    moveTo(graph, PUMP.id, 2000, 260)                                                 // out of the picture
    draw(graph)
    expect(besideBox()!.style.visibility).toBe('hidden')
  })

  it.each([false, true])('a click: the whole card, asked once; the 2nd click of a double-click does nothing (details hidden, full screen: %s)', async (hidden) => {
    const fetch = await openInside(hidden)
    if (hidden) fireEvent.click(screen.getByRole('button', { name: /Full screen/ }))
    draw(lastGraph())
    const button = document.querySelector<HTMLElement>('[data-near="card"]')!
    expect(button).toHaveAccessibleName(NAME)
    fireEvent.click(button, { detail: 2 })
    expect(asked(fetch, nodeUrl(PUMP))).toBe(0)
    fireEvent.click(button, { detail: 1 })
    await waitFor(() => expect(screen.getByText(`Everything about ${PUMP.label}`)).toBeInTheDocument())
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)
    expect(besideBox()).toHaveTextContent(/^↩Back to [^↩]+ view$/)
  })

  it('for the page assistant it is a button: no question (a click on a card does)', async () => {
    await openInside()
    for (const button of screen.getAllByRole('button', { name: /^Show connections/, hidden: true })) expect(askOfClick(button)).toBeNull()
  })
})
