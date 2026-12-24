// 24-Dec: Show connections near the card (the Knowledge graph's 3D view): the same button beside the selected card in
// the picture (Graph3D `beside`, placed by charts/besideCard.ts) and at the top of its details - the same words, the
// same handlers as the button above the graph, which stays as it is. It follows the card, is not shown for a card whose
// connections cannot be shown or that is hidden, never fills the page assistant's question, and 2D has none.
// 3d-force-graph and ECharts are fakes; the fetch answers from test/acrossReplies.ts.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { besidePlace, crosses } from '../charts/besideCard'
import { DOUBLE } from '../charts/Graph3D'
import { askOfClick } from '../pageHelpClick'
import { PUMP, ROTOR, SAKURA, SEAL, acrossReplies, lifecycleUrl, node, nodeUrl, reply } from '../test/acrossReplies'
import { charts } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import GraphPage from './GraphPage'
import { guidedAddress } from './graphData'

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
  renderAt(guidedAddress([PUMP.id]), <GraphPage />)
  await waitFor(() => expect(lastGraph()?.ids().slice(0, 2)).toEqual([PUMP.id, ROTOR.id]))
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
})

describe('Show connections near the card (3D)', () => {
  it('beside the top card at once and at the top of its details; the button above the graph stays as it is', async () => {
    await pumpIn3d()
    const top = screen.getByRole('button', { name: 'Show connections' })              // the one above the graph: its own name
    expect(top).toHaveAttribute('aria-pressed', 'false')
    expect(top).toHaveAttribute('title', `Show connections of ${PUMP.label}: everything linked to it, around it`)
    expect(top.closest('nav')).toHaveAttribute('aria-label', 'Path')
    expect(top).not.toHaveAttribute('data-near')

    const near = screen.getAllByRole('button', { name: `Show connections of ${PUMP.label}` })
    expect(near.map((button) => button.getAttribute('data-near'))).toEqual(['card', 'panel'])
    for (const button of near) {
      expect(button.tagName).toBe('BUTTON')
      expect(button).toHaveTextContent(/^Show connections$/)                           // the same words
      expect(button).toHaveAttribute('aria-pressed', 'false')
      expect(button.className).toMatch(/\bh-7\b/)                                      // 28 px high
      expect(button.className).toContain('focus-visible:ring-3')                       // the focus ring
    }
    expect(besideBox()).toHaveAttribute('data-beside', PUMP.id)
    expect(besideBox()!.style.visibility).toBe('visible')
    expect(within(panel()).getByRole('region', { name: 'Top card details' })).toContainElement(near[1])
  })

  it('it follows the selected card: another card selected, the card moved, the camera turned behind it', async () => {
    await pumpIn3d()
    const graph = lastGraph()
    moveTo(graph, ROTOR.id, 300, 200)
    act(() => graph.click(ROTOR.id))
    await waitFor(() => expect(besideBox()).toHaveAttribute('data-beside', ROTOR.id))
    expect(beside(`Show connections of ${ROTOR.label}`)).toBeInTheDocument()
    expect(within(panel()).getByRole('button', { name: `Show connections of ${ROTOR.label}` })).toBeInTheDocument()
    draw(graph)
    const first = besideBox()!.style.transform
    expect(first).toMatch(/^translate\(\d+px, \d+px\)$/)
    expect(besideBox()!.dataset.side).toBe('right')
    const xOf = () => Number(/translate\((-?\d+)px/.exec(besideBox()!.style.transform)![1])
    expect(xOf()).toBeGreaterThan(300)                                                 // right of the card
    // the card moves (a drag, Fit's glide): the button with it
    moveTo(graph, ROTOR.id, 420, 260)
    draw(graph)
    expect(besideBox()!.style.transform).not.toBe(first)
    expect(xOf()).toBeGreaterThan(420)
    // at the picture's right edge: on the other side
    moveTo(graph, ROTOR.id, 780, 260)
    draw(graph)
    expect(besideBox()!.dataset.side).toBe('left')
    expect(xOf()).toBeLessThan(780 - 100)
    // out of the picture, or behind the camera: no button (not for a screen reader or the keyboard either)
    moveTo(graph, ROTOR.id, 2000, 260)
    draw(graph)
    expect(besideBox()!.style.visibility).toBe('hidden')
    expect(beside(`Show connections of ${ROTOR.label}`)).not.toBeInTheDocument()
    moveTo(graph, ROTOR.id, 420, 260)
    graph.cam.position = { x: 0, y: 0, z: -1000 }                                      // (the card at z 0 is in front again ...)
    graph.cam.lookAt = { x: 0, y: 0, z: -2000 }                                        // ... but the camera looks away from it
    draw(graph)
    expect(besideBox()!.style.visibility).toBe('hidden')
    graph.cam.position = { x: 0, y: 0, z: 1000 }
    graph.cam.lookAt = { x: 0, y: 0, z: 0 }
    draw(graph)
    expect(besideBox()!.style.visibility).toBe('visible')
  })

  it('a click on it does what the button above does: asked once, the connections shown, all three say Back to chain', async () => {
    const fetch = await pumpIn3d()
    const graph = lastGraph()
    fireEvent.click(beside(`Show connections of ${PUMP.label}`)!)
    await within(panel()).findByRole('region', { name: `Connections of ${PUMP.label}` })
    await waitFor(() => expect(graph.ids()).toContain(SAKURA.id))
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)
    expect(screen.getByRole('button', { name: 'Back to chain' })).toHaveAttribute('aria-pressed', 'true')    // above the graph
    const back = screen.getAllByRole('button', { name: `Back to chain: hide the connections of ${PUMP.label}` })
    expect(back.map((button) => button.getAttribute('data-near'))).toEqual(['card', 'panel'])
    for (const button of back) expect(button).toHaveTextContent(/^Back to chain$/)
    expect(besideBox()).toHaveAttribute('data-beside', PUMP.id)                         // beside the card they belong to
    // the 2nd click of a double-click on it does nothing, also when it lands on the picture (the button moved away)
    fireEvent.click(beside(/Back to chain/)!, { detail: 2 })
    act(() => graph.click(SAKURA.id))
    expect(graph.ids()).toContain(SAKURA.id)
    expect(within(panel()).getByRole('region', { name: 'Top card details' })).toBeInTheDocument()
    await new Promise((done) => setTimeout(done, DOUBLE + 30))
    // a connection selected: still beside that card, never beside the connection
    act(() => graph.click(SAKURA.id))
    await waitFor(() => expect(within(panel()).getByText(SAKURA.label, { selector: 'div' })).toBeInTheDocument())
    expect(besideBox()).toHaveAttribute('data-beside', PUMP.id)
    // the 2nd click of a double-click does nothing; a click closes them, as Back to chain above does
    fireEvent.click(beside(/Back to chain/)!, { detail: 2 })
    expect(graph.ids()).toContain(SAKURA.id)
    fireEvent.click(beside(/Back to chain/)!)
    await waitFor(() => expect(graph.ids()).not.toContain(SAKURA.id))
    expect(screen.getByRole('button', { name: 'Show connections' })).toHaveAttribute('aria-pressed', 'false')
    expect(beside(`Show connections of ${PUMP.label}`)).toBeInTheDocument()
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)                                         // the kept reply
  })

  it('the one in the details does the same', async () => {
    const fetch = await pumpIn3d()
    fireEvent.click(within(panel()).getByRole('button', { name: `Show connections of ${PUMP.label}` }))
    await within(panel()).findByRole('region', { name: `Connections of ${PUMP.label}` })
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)
    fireEvent.click(within(panel()).getByRole('button', { name: `Back to chain: hide the connections of ${PUMP.label}` }))
    await waitFor(() => expect(screen.queryByRole('region', { name: `Connections of ${PUMP.label}` })).not.toBeInTheDocument())
  })

  it('the details hidden: the button beside the card is there and works (the details open with the connections)', async () => {
    await pumpIn3d(acrossReplies(), true)
    expect(screen.queryByRole('complementary', { name: 'Node details' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Full screen/ }))
    const button = beside(`Show connections of ${PUMP.label}`)!
    expect(besideBox()!.style.visibility).toBe('visible')
    fireEvent.click(button)
    await within(panel()).findByRole('region', { name: `Connections of ${PUMP.label}` })
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
  })

  it('a card whose connections cannot be shown: none beside it; above the graph and in its details it cannot be pressed', async () => {
    const visit = node('visit', 'V-1', 'Visit V-1')
    await pumpIn3d(acrossReplies({ [lifecycleUrl([PUMP])]: { body: reply([PUMP], 'BOM_PARTS', [ROTOR, visit]) } }))
    const graph = lastGraph()
    await waitFor(() => expect(graph.ids()).toContain(visit.id))
    moveTo(graph, visit.id, 300, 200)
    act(() => graph.click(visit.id))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Show connections' })).toBeDisabled())
    expect(besideBox()).toBeNull()
    expect(within(panel()).getByRole('button', { name: `Show connections of ${visit.label}` })).toBeDisabled()
    act(() => graph.click(ROTOR.id))
    await waitFor(() => expect(besideBox()).toHaveAttribute('data-beside', ROTOR.id))
  })

  it('a card hidden while another card\'s connections are shown has none beside it', async () => {
    await pumpIn3d()
    const graph = lastGraph()
    fireEvent.click(within(panel()).getByRole('button', { name: ROTOR.label }))        // the rotor selected, its connections shown
    await waitFor(() => expect(besideBox()).toHaveAttribute('data-beside', ROTOR.id))
    moveTo(graph, ROTOR.id, 300, 200)
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await within(panel()).findByRole('region', { name: `Connections of ${ROTOR.label}` })
    // back to the top card in the details: it is hidden in the picture (the rotor's connections stay shown)
    fireEvent.click(within(panel()).getByRole('button', { name: `Back to ${PUMP.label}` }))
    await waitFor(() => expect(besideBox()).toHaveAttribute('data-beside', PUMP.id))
    draw(graph)
    expect(besideBox()!.style.visibility).toBe('hidden')
    expect(beside(/Show connections/)).not.toBeInTheDocument()
  })

  it('it is a button for the page assistant too: a click on it offers no question (a click on a card does)', async () => {
    await pumpIn3d()
    const offered = vi.fn()
    document.addEventListener('page-help-ask', offered)
    try {
      act(() => lastGraph().click(SEAL.id))
      await waitFor(() => expect(besideBox()).toHaveAttribute('data-beside', SEAL.id))
      expect(offered).toHaveBeenCalledTimes(1)                                          // the card itself
      for (const button of screen.getAllByRole('button', { name: `Show connections of ${SEAL.label}`, hidden: true })) {
        expect(askOfClick(button)).toBeNull()
        expect(askOfClick(button.querySelector('svg')!)).toBeNull()
      }
      fireEvent.click(within(panel()).getByRole('button', { name: `Show connections of ${SEAL.label}` }))
      fireEvent.click(document.querySelector<HTMLElement>('.graph3d-beside button')!)
      expect(offered).toHaveBeenCalledTimes(1)
    } finally {
      document.removeEventListener('page-help-ask', offered)
    }
  })

  it('2D: no Show connections anywhere (the view has none), in 3D again all three', async () => {
    fakeFetch(acrossReplies())
    renderAt(guidedAddress([PUMP.id]), <GraphPage />)
    await screen.findByRole('button', { name: '3D view' })
    expect(screen.queryByRole('button', { name: /Show connections/ })).not.toBeInTheDocument()
    expect(besideBox()).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: '3D view' }))
    await waitFor(() => expect(lastGraph()?.ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(screen.getAllByRole('button', { name: /Show connections/ })).toHaveLength(3)
    fireEvent.click(screen.getByRole('button', { name: '2D view' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: /Show connections/ })).not.toBeInTheDocument())
  })

  it('no word about where the data comes from', async () => {
    await pumpIn3d()
    const words = [...document.querySelectorAll('[data-near]')].map((button) =>
      `${button.textContent} ${button.getAttribute('aria-label')} ${button.getAttribute('title')}`).join(' ')
    expect(words).not.toMatch(/demo|simulat|synthetic|sample|generated|real data/i)
  })
})
