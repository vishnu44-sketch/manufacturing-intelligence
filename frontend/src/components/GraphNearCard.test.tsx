// 24-Dec: Show connections near the card (the Knowledge graph's 3D view): the button beside the selected card in the
// picture (Graph3D `beside`, placed by charts/besideCard.ts) and at the top of its details. 28-Dec: it puts that card in the
// middle with ITS connections; the card in the middle has none. It follows the card and never fills the page assistant's
// question; in 2D it stands in the details.
// 3d-force-graph and ECharts are fakes; the fetch answers from test/acrossReplies.ts.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { besidePlace, crosses } from '../charts/besideCard'
import { askOfClick } from '../pageHelpClick'
import { OTHER, PUMP, SAKURA, acrossReplies, nodeUrl } from '../test/acrossReplies'
import { charts } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import GraphPage from './GraphPage'
import { placeAddress } from './graphData'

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

const panel = () => screen.getByRole('complementary', { name: 'Node details' })
const asked = (fetch: ReturnType<typeof fakeFetch>, url: string) => fetch.mock.calls.filter(([u]) => String(u) === url).length
/** The box in the picture that holds the button beside a card (null: none), and its button. */
const besideBox = () => document.querySelector<HTMLElement>('.graph3d-beside')
const beside = (name: string | RegExp) => within(besideBox() as HTMLElement).queryByRole('button', { name })
/** The library draws a frame (the camera or a card moved). */
const draw = (graph: FakeForceGraph) => act(() => { (graph.stage as unknown as { onBeforeRender: () => void }).onBeforeRender() })
/** Puts a card somewhere in the picture (the fake's screen is the graph's own x and y). */
const moveTo = (graph: FakeForceGraph, id: string, x: number, y: number) => Object.assign(graph.node(id), { x, y, z: 0 })

async function pumpIn3d(replies: Replies = acrossReplies(), hidden = false) {
  const fetch = fakeFetch(replies)
  window.localStorage.setItem('mi.graphView', '3d')
  if (hidden) window.localStorage.setItem('mi.graphPanel', 'hidden')
  renderAt(placeAddress(PUMP.id), <GraphPage />)
  await waitFor(() => expect(lastGraph()?.ids()).toContain(SAKURA.id))
  return fetch
}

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

  it('24-Dec: the lines from the card to its groups are kept clear too - the other side, else a corner of the picture', () => {
    const mine = [disc(400, 250), label(400, 250)]
    const to = (x: number, y: number) => ({ x1: 400, y1: 250, x2: x, y2: y })
    const right = [to(520, 80), to(520, 200), to(520, 300), to(520, 420)]
    expect(crosses(right[1], boxAt({ x: 428, y: 236 }))).toBe(true)              // right of the disc: on a line
    expect(crosses(right[1], boxAt({ x: 232, y: 236 }))).toBe(false)
    const place = besidePlace(mine[0], mine, size, area, [], right)!
    expect(place.side).toBe('left')                                             // groups on the right only: left of the item
    expect(right.some((line) => crosses(line, boxAt(place)))).toBe(false)
    // groups on both sides, steep lines up and down as well: no side is free - a corner of the picture (top left first)
    const both = [...right, to(280, 80), to(280, 200), to(280, 300), to(280, 420), to(440, 60), to(360, 60), to(440, 460), to(360, 460)]
    const corner = besidePlace(mine[0], mine, size, area, [], both)!
    expect(corner).toEqual({ x: 6, y: 6, side: 'corner' })
    expect(both.some((line) => crosses(line, boxAt(corner)))).toBe(false)
    expect(covers(boxAt(corner), mine[0]) || covers(boxAt(corner), mine[1])).toBe(false)
    // a card in that corner: the next corner
    expect(besidePlace(mine[0], mine, size, area, [{ left: 0, right: 200, top: 0, bottom: 60 }], both)).toEqual({ x: 6, y: 466, side: 'corner' })
    // without lines nothing changes: no corner is ever taken
    expect(besidePlace(mine[0], mine, size, area, [disc(480, 250), disc(320, 250)])!.side).toBe('above')
  })

  it('28-Dec: a card of a tidy grid, cards on every side: on its own lower edge, never over another card', () => {
    const chip = (x: number, y: number) => ({ left: x - 60, right: x + 60, top: y - 14, bottom: y + 40 })
    const around = [chip(400, 180), chip(400, 320), chip(530, 250), chip(270, 250), chip(530, 180), chip(270, 180), chip(530, 320), chip(270, 320)]
    const place = besidePlace(chip(400, 250), [chip(400, 250)], size, area, around, [], true)!
    expect(place.side).toBe('edge')
    expect(place.x + size.width / 2).toBe(400)
    expect(besidePlace(chip(400, 250), [chip(400, 250)], size, area, [], [], true)!.side).not.toBe('edge')   // room beside it: there
  })
})

describe('Show connections near the card', () => {
  const select = async (graph: FakeForceGraph, id = SAKURA.id) => {
    moveTo(graph, id, 300, 200)
    act(() => graph.click(id))
    await waitFor(() => expect(besideBox()).toHaveAttribute('data-beside', id))
    draw(graph)
  }

  it('none for the card in the middle; a card clicked: beside it and at the top of its details, the same words', async () => {
    await pumpIn3d()
    expect(screen.queryByRole('button', { name: /Show connections/ })).not.toBeInTheDocument()
    expect(besideBox()).toBeNull()
    await select(lastGraph())
    const near = screen.getAllByRole('button', { name: `Show connections of ${SAKURA.label}` })
    expect(near.map((button) => button.getAttribute('data-near'))).toEqual(['card', 'panel'])
    for (const button of near) {
      expect(button).toHaveTextContent(/^Show connections$/)
      expect(button.className).toContain('focus-visible:ring-3')                       // the focus ring
      expect(`${button.textContent} ${button.title}`).not.toMatch(/chain|demo|simulat|synthetic|sample/i)
    }
    expect(within(panel()).getByRole('region', { name: 'Card details' })).toContainElement(near[1])
  })

  it('it follows the selected card: the card moved, the camera turned behind it', async () => {
    await pumpIn3d()
    const graph = lastGraph()
    await select(graph)
    const first = besideBox()!.style.transform
    expect(first).toMatch(/^translate\(\d+px, \d+px\)$/)
    moveTo(graph, SAKURA.id, 420, 260)
    draw(graph)
    expect(besideBox()!.style.transform).not.toBe(first)
    // out of the picture, or behind the camera: no button (not for a screen reader or the keyboard either)
    moveTo(graph, SAKURA.id, 2000, 260)
    draw(graph)
    expect(besideBox()!.style.visibility).toBe('hidden')
    expect(beside(`Show connections of ${SAKURA.label}`)).not.toBeInTheDocument()
    moveTo(graph, SAKURA.id, 420, 260)
    draw(graph)
    expect(besideBox()!.style.visibility).toBe('visible')
    act(() => graph.click(OTHER.id))
    await waitFor(() => expect(besideBox()).toHaveAttribute('data-beside', OTHER.id))
  })

  it.each(['card', 'panel'] as const)('a click on the one at the %s: that card in the middle with its connections, asked once', async (place) => {
    const fetch = await pumpIn3d()
    await select(lastGraph())
    const button = document.querySelector<HTMLElement>(`[data-near="${place}"]`)!
    fireEvent.click(button, { detail: 2 })                                              // the 2nd click of a double-click: nothing
    expect(asked(fetch, nodeUrl(SAKURA))).toBe(0)
    fireEvent.click(button, { detail: 1 })
    await within(panel()).findByRole('region', { name: `Connections of ${SAKURA.label}` })
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(SAKURA.id))
    expect(asked(fetch, nodeUrl(SAKURA))).toBe(1)
    expect(besideBox()).toBeNull()
  })

  it('the details hidden, in full screen: a click on a card opens them, the button beside it works', async () => {
    await pumpIn3d(acrossReplies(), true)
    expect(screen.queryByRole('complementary', { name: 'Node details' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Full screen/ }))
    await select(lastGraph())
    fireEvent.click(beside(`Show connections of ${SAKURA.label}`)!)
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(SAKURA.id))
    expect(screen.getByRole('button', { name: 'Exit full screen' })).toBeInTheDocument()
  })

  it('it is a button for the page assistant too: a click on it offers no question (a click on a card does)', async () => {
    await pumpIn3d()
    const offered = vi.fn()
    document.addEventListener('page-help-ask', offered)
    try {
      await select(lastGraph())
      expect(offered).toHaveBeenCalledTimes(1)                                          // the card itself
      for (const button of screen.getAllByRole('button', { name: `Show connections of ${SAKURA.label}`, hidden: true })) {
        expect(askOfClick(button)).toBeNull()
        expect(askOfClick(button.querySelector('svg')!)).toBeNull()
      }
    } finally {
      document.removeEventListener('page-help-ask', offered)
    }
  })
})
