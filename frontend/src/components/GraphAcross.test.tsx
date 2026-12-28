// 22-Dec: Show connections in the Knowledge graph (3D only): the button is in 3D and never in 2D; a click asks
// GET /api/graph/node for the card and lists its connections per band (a product: the customers who bought it, its
// category, its catalogue page); in 3D the chain's other cards HIDE (with motion: they fly into the card first, then
// the connections come out of it band by band; at once for less motion) and the connections stand around the card,
// joined by one trunk line per band to a junction and thin lines from there to each card. Back to chain plays it
// in reverse and every card is back at exactly its place. A double-click on a connection starts a new chain from
// it (a new history entry); a document page only shows its details; Back to chain and a new step close it; an error
// shows Try again; no connections says so; a reply is asked only once. The layout (acrossLayout): no two cards or
// headings overlap. 23-Dec: many products by category first, at most 25 cards of a band, the search past them. 3d-force-graph and ECharts are fakes; the fetch answers from test/acrossReplies.ts.
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ACROSS_COPY, ACROSS_EDGE, acrossView, canDrillAcross, canStartChain, byCategory, findWords, isCategoryCard, makeRoom, shownAcross } from './graphAcrossData'
import { Group, type Sprite, ShaderLib } from 'three'
import { ACROSS_HEAD, ACROSS_MS, type AcrossCard, BACK, GATHER_TOTAL, JUNCTION, MORE, acrossGroups, acrossLayout } from '../charts/Graph3D'
import { type AcrossGroup3D, ACROSS_JOIN, FIT_PAD, MORE_SIZE, ZOOM_ROOM, acrossPicture, chipSizes, moreId, wrapName } from '../charts/acrossLayout'
import type { GraphLifecycleReply, GraphNode, GraphNodeReply } from '../types'
import { charts } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import {
  BUYERS, CATEGORIES, MANY_ACROSS, MOTORS, PUMPS, SAKURA_ACROSS, SAKURA_CHAIN, productsReply, SELLERS, STATES, foundReply,
  MILL, MOTOR, OTHER, PAGE, PUMP, PUMP_ACROSS, ROTOR, ROTOR_ACROSS, SAKURA, SEAL, TROCHOID, acrossReplies, lifecycleUrl, node, nodeUrl, reply,
} from '../test/acrossReplies'
import GraphPage from './GraphPage'
import { READ_LIMIT } from './GraphGuided'
import { TYPE_COLOURS, TYPE_NAMES, guidedAddress } from './graphData'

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
})

const panel = () => screen.getByRole('complementary', { name: 'Node details' })
const acrossBox = (label = PUMP.label) => within(panel()).getByRole('region', { name: `Connections of ${label}` })
const stepsInAddress = () => new URLSearchParams(window.location.search).getAll('step')
const asked = (fetch: ReturnType<typeof fakeFetch>, url: string) => fetch.mock.calls.filter(([u]) => String(u) === url).length

/** The page at the pump's chain, in 3D (the browser's choice kept, as GraphPage reads it). */
async function pumpIn3d(replies: Replies = acrossReplies()) {
  const fetch = fakeFetch(replies)
  window.localStorage.setItem('mi.graphView', '3d')
  renderAt(guidedAddress([PUMP.id]), <GraphPage />)
  await waitFor(() => expect(lastGraph()?.ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
  return fetch
}

type Link = { source: string; target: string; edge: { id: string }; width: number; trunk?: string }

/** The cards the 3D drawing holds (not the bands' junctions). */
const cards = (graph: FakeForceGraph) => graph.ids().filter((id: string) => !id.startsWith(JUNCTION) && !id.startsWith(MORE) && !id.startsWith(BACK))
const tiles = (graph: FakeForceGraph) => graph.ids().filter((id: string) => id.startsWith(MORE))
/** The words of a card's (or tile's) picture. */
const textOf = (graph: FakeForceGraph, id: string) => (drawnOf(graph, id).children as Sprite[])
  .filter((sprite) => sprite.visible && sprite.userData.text).map((sprite) => sprite.userData.text).join('|')
const junctionIds = (graph: FakeForceGraph) => graph.ids().filter((id: string) => id.startsWith(JUNCTION))
/** The pictures of a card as the library would get them now (its group: visible, scale, opacity). */
const drawnOf = (graph: FakeForceGraph, id: string) => graph.props.nodeThreeObject(graph.node(id)) as Group
const opacityOf = (graph: FakeForceGraph, id: string) => (drawnOf(graph, id).children[0] as Sprite).material.opacity
const spotOf = (graph: FakeForceGraph, id: string) => ({ x: graph.node(id).x, y: graph.node(id).y, z: graph.node(id).z })
/** The captions in the scene (the layers' and the bands' headings). */
const words = (graph: FakeForceGraph) => graph.stage.children.filter((child: unknown) => child instanceof Group)
  .flatMap((group: Group) => group.children as Sprite[]).filter((sprite: Sprite) => sprite.userData.kind === 'caption')
const shown = (graph: FakeForceGraph, link: Link) => graph.props.linkVisibility(link) as boolean

/** The browser allows motion; requestAnimationFrame by hand (frame(ms): every waiting frame, ms later). */
function byHand() {
  vi.stubGlobal('matchMedia', (media: string) => ({ matches: false, media, onchange: null, addEventListener: () => {},
    removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false }))
  const waiting = new Map<number, FrameRequestCallback>()
  let next = 1
  let now = 1000
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { waiting.set(next, callback); return next++ })
  vi.stubGlobal('cancelAnimationFrame', (id: number) => { waiting.delete(id) })
  const frame = (ms: number) => act(() => {
    now += ms
    const due = [...waiting.values()]
    waiting.clear()
    due.forEach((callback) => callback(now))
  })
  return { frame, waiting }
}

/** Do two boxes (x from left to right, y from bottom to top) overlap? */
const overlap = (a: number[], b: number[]) => a[0] < b[1] && b[0] < a[1] && a[2] < b[3] && b[2] < a[3]


describe('the bands across a card (graphAcrossData)', () => {
  it('a product: its customers (2 of 14, with what they bought), its category and its page - each once, linked from the card', () => {
    const view = acrossView(PUMP_ACROSS, PUMP.id)
    expect(view.groups.map((group) => [group.title, group.link, group.shown, group.total])).toEqual([
      ['Customers', 'Bought', 2, 14], ['Categories', 'In category', 1, 1], ['Document pages', 'Covered by', 1, 1]])
    expect(view.groups[0].amount).toBe(600000)
    expect(view.nodes.map((one) => one.id)).toEqual([SAKURA.id, OTHER.id, TROCHOID.id, PAGE.id])
    expect(view.edges.every((edge) => edge.id.startsWith(ACROSS_EDGE))).toBe(true)
  })

  it('a BOM card (its one-step bands): by band; the card drawn as a copy keeps the links on the drawn id', () => {
    const view = acrossView(ROTOR_ACROSS, `${ROTOR.id}#again`)
    expect(view.groups.map((group) => [group.title, group.cards.map((card) => card.node.id)])).toEqual([
      ['Used in', [PUMP.id, MOTOR.id]], ['Supplied by', [MILL.id]]])
    expect(view.edges.map((edge) => edge.source)).toEqual(Array(3).fill(`${ROTOR.id}#again`))
  })

  it('which cards may be drilled across, and which may start a chain', () => {
    expect(canDrillAcross(PUMP)).toBe(true)
    expect(canDrillAcross(node('visit', 'SV-1', 'Visit'))).toBe(false)              // the server has no node reply for it
    expect(canStartChain(SAKURA)).toBe(true)
    expect(canStartChain(PAGE)).toBe(false)                                       // a document page: its details only
  })

  // the layout of the connections (px from the anchor, y up): cards of a real width, headings as wide as their text
  const ANCHOR = { side: 90, up: 34, down: 84 }
  const headW = (caption: string) => caption.length * 7
  const bandsOf = (counts: Record<string, number>) => Object.entries(counts)
    .map(([title, n]) => ({ title, ids: Array.from({ length: n }, (_, i) => `${title}-${i}`) }))
  const sizesOf = (groups: { ids: string[] }[], w = (i: number) => 110 - (i % 3) * 20): Map<string, AcrossCard> =>
    new Map(groups.flatMap((group) => group.ids).map((id, i) => [id, { w: w(i), up: 13, down: 42 }]))
  /** Every card's box, every heading's box (px, x from left to right, y from bottom to top) of a layout. */
  const boxesOf = (plan: ReturnType<typeof acrossLayout>, sizes: Map<string, AcrossCard>) => ({
    cards: [...plan.spots].map(([id, spot]) => {
      const size = sizes.get(id)!
      return [spot.x - size.w / 2, spot.x + size.w / 2, spot.y - size.down, spot.y + size.up]
    }),
    heads: plan.heads.map((head) => [head.x, head.x + head.width, head.y - ACROSS_HEAD / 2, head.y + ACROSS_HEAD / 2]),
  })

  it('the connections of a customer (25 products, 1, 1, 2): no two cards, no two headings overlap, all in the drawing', () => {
    const groups = bandsOf({ Products: 25, 'Sales people': 1, 'States / countries': 1, 'Sale types': 2 })
    const sizes = sizesOf(groups)
    const plan = acrossLayout(groups, sizes, ANCHOR, { width: 1100, height: 640 }, headW)
    expect(plan.spots.size).toBe(29)
    expect(plan.scale).toBeLessThanOrEqual(1)                                         // it fits: the camera needs no step back
    const { cards: boxes, heads } = boxesOf(plan, sizes)
    const anchor = [-ANCHOR.side, ANCHOR.side, -ANCHOR.down, ANCHOR.up]
    boxes.forEach((box, i) => {
      expect(overlap(box, anchor)).toBe(false)
      boxes.slice(i + 1).forEach((other) => expect(overlap(box, other)).toBe(false))
      heads.forEach((head) => expect(overlap(box, head)).toBe(false))
    })
    heads.forEach((head, i) => heads.slice(i + 1).forEach((other) => expect(overlap(head, other)).toBe(false)))
    expect(plan.heads.map((head) => head.caption)).toEqual(['Products · 25', 'Sales people · 1', 'States / countries · 1', 'Sale types · 2'])
    // side by side: at least a whole card width apart (the wider of the two halves each) and a gap
    const spots = [...plan.spots.values()]
    for (const a of spots) for (const b of spots) if (a !== b && a.y === b.y) expect(Math.abs(a.x - b.x)).toBeGreaterThanOrEqual(110 + 10)
  })

  it('each band: its heading over its cards, its junction just before its heading on the anchor\'s side, the trunk room clear', () => {
    const groups = bandsOf({ Customers: 2, Categories: 1, 'Document pages': 1 })
    const sizes = sizesOf(groups, () => 60)
    const plan = acrossLayout(groups, sizes, ANCHOR, { width: 1000, height: 560 }, headW)
    groups.forEach((group, band) => {
      const head = plan.heads[band]
      const join = plan.junctions[band]
      const mine = group.ids.map((id) => plan.spots.get(id)!)
      for (const spot of mine) {
        expect(spot.x).toBeGreaterThan(ANCHOR.side)                                 // one side does: right of the anchor
        expect(spot.y + 13).toBeLessThanOrEqual(head.y - ACROSS_HEAD / 2)            // under its heading
        expect(spot.x - 30).toBeGreaterThan(join.x)                                  // right of its junction
      }
      expect(join.x).toBeGreaterThan(ANCHOR.side)                                    // the trunk passes no card
      expect(join.x).toBeLessThan(head.x)
      // 24-Dec: no box around a band - its line ends in a dot just before its heading, at the heading's height: it
      // runs only in the room between the anchor and the bands and passes no card and no words
      expect(join.x).toBe(head.x - ACROSS_JOIN)
      expect(join.y).toBe(head.y)
      expect('panel' in join).toBe(false)
    })
    // the box the camera shows: the anchor and the bands' own blocks, nothing around them
    const all = [...plan.spots.values()]
    expect(plan.box.left).toBe(-ANCHOR.side)
    expect(plan.box.right).toBeGreaterThanOrEqual(Math.max(...all.map((spot) => spot.x + 30), ...plan.heads.map((head) => head.x + head.width)))
    expect(plan.box.top).toBeCloseTo(plan.heads[0].y + ACROSS_HEAD / 2)
    expect(plan.heads.map((head) => head.y)).toEqual([...plan.heads.map((head) => head.y)].sort((a, b) => b - a)) // top down
    expect(plan.box.top + plan.box.bottom).toBeCloseTo(0)  // the stack centred on the anchor's row
  })

  it('a band\'s "+N more" tile stands right after its last card (the left of its place)', () => {
    const groups: AcrossGroup3D[] = [{ title: 'Customers', ids: ['a', 'b', 'c', 'd', 'e'], total: 12, more: 5 }, { title: 'Sale types', ids: ['x', 'y'] }]
    const chip = { w: 200, h: 50 }
    const plan = acrossLayout(groups, chipSizes(groups, chip), ANCHOR, { width: 1100, height: 640 }, headW)
    const tile = plan.spots.get(moreId(groups[0]))!
    const last = plan.spots.get('e')!
    const first = plan.spots.get('a')!
    // its left end where a card's would be: in the row of the last card right after it, or under the first card
    const lefts = [...plan.spots.values()].filter((spot) => spot !== tile).map((spot) => spot.x - chip.w / 2)
    expect(lefts).toContain(tile.x - MORE_SIZE.w / 2)
    if (tile.y === last.y) expect(tile.x - MORE_SIZE.w / 2).toBeGreaterThan(last.x + chip.w / 2)
    else expect(tile.x - MORE_SIZE.w / 2).toBe(first.x - chip.w / 2)
    expect(tile.x + MORE_SIZE.w / 2).toBeLessThanOrEqual(plan.box.right)
    expect(tile.y - MORE_SIZE.h / 2).toBeGreaterThanOrEqual(plan.box.bottom)
    // a band on the left of the anchor: its heading at its right end, its junction just after it (on the anchor's side)
    const many = bandsOf({ Products: 12, Second: 6, Third: 3, Fourth: 2 })
    const narrow = acrossLayout(many, sizesOf(many, () => 90), ANCHOR, { width: 1400, height: 330 }, headW)
    const leftJoins = narrow.junctions.filter((join) => join.x < 0)
    expect(leftJoins.length).toBeGreaterThan(0)
    for (const join of leftJoins) {
      const head = narrow.heads.find((one) => one.band === join.band)!
      expect(join.x).toBe(head.x + head.width + ACROSS_JOIN)
      expect(join.y).toBe(head.y)
      expect(join.x).toBeLessThan(-ANCHOR.side)
      for (const id of many[join.band].ids) expect(narrow.spots.get(id)!.x + 45).toBeLessThanOrEqual(head.x + head.width + 0.001)
    }
  })

  it('too tall for one side: the next bands go left of the anchor (still clear of each other); a long heading widens its block', () => {
    const groups = bandsOf({ Products: 12, 'A very long heading for one card': 1, Third: 3, Fourth: 2 })
    const sizes = sizesOf(groups, () => 90)
    const plan = acrossLayout(groups, sizes, ANCHOR, { width: 1400, height: 330 }, headW)
    const left = [...plan.spots.values()].filter((spot) => spot.x < 0)
    expect(left.length).toBeGreaterThan(0)
    for (const spot of left) expect(spot.x).toBeLessThan(-ANCHOR.side)
    const joinsLeft = plan.junctions.filter((join) => join.x < 0)
    for (const join of joinsLeft) expect(join.x).toBeLessThan(-ANCHOR.side)
    const { cards: boxes, heads } = boxesOf(plan, sizes)
    boxes.forEach((box, i) => boxes.slice(i + 1).forEach((other) => expect(overlap(box, other)).toBe(false)))
    heads.forEach((head, i) => heads.slice(i + 1).forEach((other) => expect(overlap(head, other)).toBe(false)))
    heads.forEach((head) => boxes.forEach((box) => expect(overlap(head, box)).toBe(false)))
  })

  it('the bands: as given (each card once, only the ones drawn), the rest by type; none given: one per type', () => {
    const types: Record<string, GraphNode['type']> = { s: 'customer', o: 'customer', t: 'category', p: 'document' }
    const typeOf = (id: string) => types[id]
    expect(acrossGroups(['s', 'o', 't', 'p'], typeOf, [{ title: 'Customers', ids: ['s', 'x', 'o'] }, { title: 'Again', ids: ['s'] }]))
      .toEqual([{ title: 'Customers', ids: ['s', 'o'] }, { title: TYPE_NAMES.category, ids: ['t'] }, { title: TYPE_NAMES.document, ids: ['p'] }])
    expect(acrossGroups(['t', 's', 'o'], typeOf).map((group) => [group.title, group.ids]))
      .toEqual([[TYPE_NAMES.category, ['t']], [TYPE_NAMES.customer, ['s', 'o']]])
  })

})

describe('Show connections in the Knowledge graph (3D only)', () => {
  it('with motion: the chain\'s cards fly into the card and hide, then the connections come out band by band; Back to chain in reverse', async () => {
    const { frame, waiting } = byHand()
    await pumpIn3d()
    const graph = lastGraph()
    const rotorHome = spotOf(graph, ROTOR.id)
    const sealHome = spotOf(graph, SEAL.id)
    const away = (id: string) => Math.hypot(graph.node(id).x, graph.node(id).y)   // from the pump (in the middle)
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(waiting.size).toBeGreaterThan(0))
    // 1. the band goes into the pump first - nothing new drawn yet
    frame(16)
    frame(120)
    expect(cards(graph)).toEqual([PUMP.id, ROTOR.id, SEAL.id])
    expect(graph.node(ROTOR.id).fx).toBe(graph.node(ROTOR.id).x)                       // held on its way
    expect(away(ROTOR.id)).toBeLessThan(Math.hypot(rotorHome.x, rotorHome.y))
    expect(opacityOf(graph, ROTOR.id)).toBeLessThan(1)                                 // fading out
    expect(drawnOf(graph, ROTOR.id).scale.x).toBeLessThan(1)                           // and shrinking
    expect(opacityOf(graph, PUMP.id)).toBe(1)                                          // the pump stays
    frame(GATHER_TOTAL * 2)
    // 2. then the connections are drawn, starting in the pump, unseen; the band hidden at its own places
    await waitFor(() => expect(cards(graph)).toContain(SAKURA.id))
    expect(drawnOf(graph, ROTOR.id).visible).toBe(false)
    expect(spotOf(graph, ROTOR.id)).toEqual(rotorHome)
    const sakura = graph.node(SAKURA.id)
    expect(away(SAKURA.id)).toBeCloseTo(0)                                               // in the pump
    expect(opacityOf(graph, SAKURA.id)).toBe(0)
    frame(16)
    frame(150)
    expect(away(SAKURA.id)).toBeGreaterThan(0)                                          // on its way out, held
    expect(sakura.fx).toBe(sakura.x)
    expect(opacityOf(graph, SAKURA.id)).toBeGreaterThan(0)
    expect(opacityOf(graph, PAGE.id)).toBe(0)                                            // the last band: not out yet
    frame(ACROSS_MS * 2)
    expect(sakura.fx).toBeUndefined()                                                    // there: let go at its place
    expect(graph.node(PAGE.id).fx).toBeUndefined()
    expect(away(SAKURA.id)).toBeGreaterThan(0)
    expect(drawnOf(graph, SAKURA.id).scale.x).toBe(1)
    expect(opacityOf(graph, PAGE.id)).toBe(1)
    expect(graph.props.linkDirectionalParticles).toBeUndefined()                        // no moving dots on any link

    // 3. Back to chain: the connections go into the pump first (still drawn), then the band comes out of it
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(waiting.size).toBeGreaterThan(0))
    frame(16)
    frame(120)
    expect(cards(graph)).toContain(SAKURA.id)
    expect(opacityOf(graph, SAKURA.id)).toBeLessThan(1)
    frame(GATHER_TOTAL * 2)
    await waitFor(() => expect(cards(graph)).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(junctionIds(graph)).toEqual([])
    expect(drawnOf(graph, ROTOR.id).visible).toBe(true)
    expect(away(ROTOR.id)).toBeCloseTo(0)                                                // out of the pump ...
    expect(opacityOf(graph, ROTOR.id)).toBe(0)
    frame(16)
    frame(ACROSS_MS * 2)
    expect(spotOf(graph, ROTOR.id)).toEqual(rotorHome)                                   // ... to exactly its place
    expect(spotOf(graph, SEAL.id)).toEqual(sealHome)
    expect(graph.node(ROTOR.id).fx).toBeUndefined()
    expect(opacityOf(graph, ROTOR.id)).toBe(1)
    expect(graph.data.links.every((link: Link) => shown(graph, link))).toBe(true)
  })

  it('with motion: Back to chain while the connections still come out: they go in again and the chain is back', async () => {
    const { frame, waiting } = byHand()
    await pumpIn3d()
    const graph = lastGraph()
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(waiting.size).toBeGreaterThan(0))
    frame(16)
    frame(GATHER_TOTAL * 2)
    await waitFor(() => expect(cards(graph)).toContain(SAKURA.id))
    frame(16)
    frame(100)                                                                         // half way out
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    for (let i = 0; i < 12; i++) frame(100)
    await waitFor(() => expect(cards(graph)).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    for (let i = 0; i < 12; i++) frame(100)
    expect(opacityOf(graph, ROTOR.id)).toBe(1)
    expect(drawnOf(graph, ROTOR.id).visible).toBe(true)
  })

  it('less motion: the swap at once - no frame asked for, every card at its place', async () => {
    await pumpIn3d()
    const graph = lastGraph()
    const rotorHome = spotOf(graph, ROTOR.id)
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(cards(graph)).toContain(SAKURA.id))
    expect(drawnOf(graph, ROTOR.id).visible).toBe(false)
    expect(graph.node(SAKURA.id).fx).toBeUndefined()
    expect(opacityOf(graph, SAKURA.id)).toBe(1)
    expect(Math.hypot(graph.node(SAKURA.id).x, graph.node(SAKURA.id).y)).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(cards(graph)).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(spotOf(graph, ROTOR.id)).toEqual(rotorHome)
    expect(drawnOf(graph, ROTOR.id).visible).toBe(true)
  })

  it('2D has no Show connections button; the 3D view has it', async () => {
    fakeFetch(acrossReplies())
    renderAt(guidedAddress([PUMP.id]), <GraphPage />)
    await screen.findByRole('button', { name: '3D view' })
    expect(screen.queryByRole('button', { name: 'Show connections' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '3D view' }))
    await waitFor(() => expect(lastGraph()?.ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(screen.getByRole('button', { name: 'Show connections' })).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(screen.getByRole('button', { name: '2D view' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Show connections' })).not.toBeInTheDocument())
  })

  it('a click lists the product\'s connections and draws them around it, one trunk per band; the chain\'s cards hidden', async () => {
    const fetch = await pumpIn3d()
    const graph = lastGraph()
    const rotorHome = spotOf(graph, ROTOR.id)
    const bandLinkBefore = graph.data.links.find((one: Link) => one.edge.id.includes(ROTOR.id)) as Link
    const muted = graph.props.linkColor(bandLinkBefore)
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const box = await waitFor(() => acrossBox())
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)
    const customers = await within(box).findByRole('region', { name: 'Customers' })
    expect(customers).toHaveTextContent('2 of 14')
    expect(customers).toHaveTextContent('INR 6 L')
    expect(within(customers).getAllByRole('button').map((b) => b.textContent)).toEqual([SAKURA.label, OTHER.label])
    expect(customers).toHaveTextContent('Search to find the other 12')                        // the server sent no more
    expect(within(customers).getByText('INR 4.2 L · 3 invoices')).toBeInTheDocument()       // what Sakura bought of it
    expect(within(box).getByRole('region', { name: 'Categories' })).toHaveTextContent(TROCHOID.label)
    expect(within(box).getByRole('region', { name: 'Document pages' })).toHaveTextContent(PAGE.label)
    expect(screen.getByText(`Connections of ${PUMP.label}: 4 of 16 cards - click one for its details, double-click it to start a new chain there`)).toBeInTheDocument()

    // 3D: the connections added, one junction per band
    await waitFor(() => expect(cards(graph)).toEqual([PUMP.id, ROTOR.id, SEAL.id, SAKURA.id, OTHER.id, TROCHOID.id, PAGE.id]))
    const joins = junctionIds(graph)
    expect(joins).toHaveLength(3)
    // the chain's cards hidden (not faint): not drawn, never picked, no tooltip; their links and the layers' captions
    // not drawn either; they stay at their places
    const rotor = drawnOf(graph, ROTOR.id)
    expect(rotor.visible).toBe(false)
    expect((rotor.children as Sprite[]).every((sprite) => sprite.layers.mask === 2)).toBe(true)
    expect(drawnOf(graph, SEAL.id).visible).toBe(false)
    expect(graph.props.nodeLabel(graph.node(ROTOR.id))).toBe('')
    expect(spotOf(graph, ROTOR.id)).toEqual(rotorHome)
    const bandLink = graph.data.links.find((one: Link) => !one.edge.id.startsWith(ACROSS_EDGE) && !one.trunk) as Link
    expect(shown(graph, bandLink)).toBe(false)
    expect(words(graph).filter((sprite: Sprite) => !sprite.userData.head).every((sprite: Sprite) => !sprite.visible)).toBe(true)
    graph.click(ROTOR.id)
    expect(within(panel()).queryByRole('region', { name: 'Card details' })?.textContent ?? '').not.toContain(ROTOR.sub)
    // the pump and its connections in full
    expect(drawnOf(graph, PUMP.id).visible).toBe(true)
    expect(opacityOf(graph, PUMP.id)).toBe(1)
    expect(opacityOf(graph, SAKURA.id)).toBe(1)

    // one thick trunk per band (pump -> junction), in the band's colour, its heading as its tooltip; 24-Dec: no line
    // from the junction to the band's cards (they ran behind the cards of their row), and no box around the band
    const trunks = graph.data.links.filter((one: Link) => one.trunk)
    expect(trunks.map((one: Link) => [one.source, graph.props.linkLabel(one)])).toEqual([
      [PUMP.id, 'Customers · 2 of 14 · Search to find the other 12'], [PUMP.id, 'Categories · 1'], [PUMP.id, 'Document pages · 1']])
    expect(trunks.map((one: Link) => one.target)).toEqual(joins)
    expect(graph.props.linkColor(trunks[0])).toBe(TYPE_COLOURS.customer)
    expect(graph.data.links.filter((one: Link) => one.edge.id.startsWith(ACROSS_EDGE))).toEqual([])
    expect(graph.data.links.filter((one: Link) => shown(graph, one))).toEqual(trunks)       // the only lines drawn
    expect(graph.props.linkDirectionalArrowLength(trunks[0])).toBe(0)
    // each line as long as its two ends' places are apart: the layout pulls no card off its place
    const apart = (a: string, b: string) => Math.hypot(graph.node(a).x - graph.node(b).x, graph.node(a).y - graph.node(b).y,
      graph.node(a).z - graph.node(b).z)
    expect(graph.linkLength(trunks[0])).toBeCloseTo(apart(PUMP.id, trunks[0].target))
    expect(graph.props.linkCurvature).toBeUndefined()                                // straight lines
    expect(graph.props.linkDirectionalParticles).toBeUndefined()
    // a junction is no card: never picked, no tooltip, not in the legend or the text for screen readers
    const join = graph.node(joins[0])
    expect(graph.props.nodeLabel(join)).toBe('')
    // what is drawn for it: only a small dot in its band's colour (no box around the band), on a layer the library's
    // hover / click never looks at; the band's cards right of it
    const drawnJoin = (graph.props.nodeThreeObject(join) as Group).children as Sprite[]
    expect(drawnJoin.map((sprite) => sprite.userData.kind)).toEqual(['junction'])
    expect(drawnJoin.every((sprite) => sprite.layers.mask === 2)).toBe(true)
    expect(drawnJoin[0].userData.colour).toBe(TYPE_COLOURS.customer)
    expect(graph.node(SAKURA.id).x).toBeGreaterThan(join.x)
    graph.props.onNodeClick(join, new MouseEvent('click'))
    expect(stepsInAddress()).toEqual([PUMP.id])
    expect(screen.getAllByRole('img').map((one) => one.getAttribute('aria-label') ?? '').join(' ')).not.toMatch(/junction/i)
    expect(document.body.textContent ?? '').not.toMatch(/junction/i)

    // around the pump, right of it (they fit on one side): each band's heading over its cards, top down
    const pump = graph.node(PUMP.id)
    for (const id of [SAKURA.id, OTHER.id, TROCHOID.id, PAGE.id]) expect(graph.node(id).x).toBeGreaterThan(pump.x)
    expect(graph.node(TROCHOID.id).y).toBeLessThan(Math.min(graph.node(SAKURA.id).y, graph.node(OTHER.id).y))
    expect(graph.node(PAGE.id).y).toBeLessThan(graph.node(TROCHOID.id).y)
    const heads = words(graph).filter((sprite: Sprite) => sprite.userData.head)
    expect(heads.map((sprite: Sprite) => sprite.userData.text)).toEqual(['Customers · 2 of 14 · Search to find the other 12', 'Categories · 1', 'Document pages · 1'])
    expect(heads.every((sprite: Sprite) => sprite.visible && sprite.material.opacity === 1)).toBe(true)
    for (const [i, id] of [SAKURA.id, TROCHOID.id, PAGE.id].entries()) expect(graph.node(id).y).toBeLessThan(heads[i].position.y)
    expect(screen.getByRole('button', { name: 'Back to chain' })).toHaveAttribute('aria-pressed', 'true')
    // the legend names only what is drawn (no Item: the chain's parts are hidden), the chain's hint line is gone
    const legend = () => document.querySelector('.graph3d [aria-hidden="true"]') as HTMLElement
    expect(legend()).toHaveTextContent(TYPE_NAMES.customer)
    expect(legend()).not.toHaveTextContent('Machined part')
    expect(screen.queryByText(/is the next stage/)).toBeNull()

    // Fit while shown: back to the picture of the pump and its connections; the hidden cards stay held, unseen
    const camera = { ...graph.cam.position }
    graph.cameraPosition({ x: 1, y: 2, z: 3 }, { x: 0, y: 0, z: 0 })
    fireEvent.click(screen.getByRole('button', { name: 'Fit' }))
    expect(graph.cam.position).toEqual(camera)
    expect(graph.cam.position.x).toBeGreaterThan(pump.x)                              // over the connections, right of the pump
    expect(graph.node(ROTOR.id).fx).toBe(rotorHome.x)

    // Back to chain: every card shown again at exactly its place, the links as before, the headings gone
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(graph.ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(drawnOf(graph, ROTOR.id).visible).toBe(true)
    expect(spotOf(graph, ROTOR.id)).toEqual(rotorHome)
    expect(graph.node(ROTOR.id).fx).toBeUndefined()
    expect(legend()).toHaveTextContent('Machined partPurchased part')                              // the parts are back in the legend
    expect(screen.getByText(/is the next stage/)).toBeInTheDocument()
    expect(words(graph).some((sprite: Sprite) => sprite.userData.head)).toBe(false)
    expect(words(graph).every((sprite: Sprite) => sprite.visible && sprite.material.opacity === 1)).toBe(true)
    expect(graph.data.links.every((one: Link) => shown(graph, one) && graph.props.linkColor(one) === muted)).toBe(true)
    expect(muted).not.toMatch(/rgba/)
  })

  it('while the connections are shown, pointing at the card names no link of the hidden cards; the chain names them again', async () => {
    await pumpIn3d()
    const graph = lastGraph()!
    const pills = () => graph.stage.children.filter((child: unknown) => child instanceof Group && child.renderOrder === 30)
      .flatMap((group: Group) => group.children as Sprite[])
    act(() => graph.hover(PUMP.id))
    expect(pills()).toHaveLength(2)                                             // the rotor's and the seal's links
    act(() => graph.hover(null))
    act(() => graph.click(PUMP.id))
    fireEvent.click(await screen.findByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(graph.ids()).toContain(SAKURA.id))
    act(() => graph.hover(PUMP.id))
    expect(pills()).toHaveLength(0)
    fireEvent.click(screen.getAllByRole('button', { name: /Back to chain/ })[0])
    await waitFor(() => expect(graph.ids()).not.toContain(SAKURA.id))
    act(() => graph.hover(PUMP.id))
    expect(pills()).toHaveLength(2)
  })

  it('a card across: one click its details, a double-click starts a new chain from it (Back returns)', async () => {
    await pumpIn3d()
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const customers = await within(await waitFor(() => acrossBox())).findByRole('region', { name: 'Customers' })
    fireEvent.click(within(customers).getByRole('button', { name: SAKURA.label }))    // the keyboard's click: at once
    const details = within(panel()).getByRole('region', { name: 'Card details' })
    expect(within(details).getByText(SAKURA.sub)).toBeInTheDocument()
    expect(within(details).getByRole('button', { name: 'Start a new chain here ›' })).toBeInTheDocument()
    expect(within(details).queryByRole('button', { name: /Go inside/ })).not.toBeInTheDocument()
    expect(lastGraph().props).toBeTruthy()

    fireEvent.doubleClick(within(customers).getByRole('button', { name: SAKURA.label }))
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(SAKURA.id))
    expect(screen.queryByRole('region', { name: `Connections of ${PUMP.label}` })).not.toBeInTheDocument()
    act(() => window.history.back())
    await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id]))
  })

  it('a document page across: its details only - no new chain from it', async () => {
    await pumpIn3d()
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const pages = await within(await waitFor(() => acrossBox())).findByRole('region', { name: 'Document pages' })
    fireEvent.doubleClick(within(pages).getByRole('button', { name: PAGE.label }))
    const details = within(panel()).getByRole('region', { name: 'Card details' })
    await waitFor(() => expect(within(details).getByText(PAGE.label)).toBeInTheDocument())
    expect(within(details).queryByRole('button', { name: /new chain/ })).not.toBeInTheDocument()
    expect(stepsInAddress()).toEqual([PUMP.id])
  })

  it('a double-click on a card across in the 3D drawing starts its chain too', async () => {
    await pumpIn3d()
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
    const graph = lastGraph()
    vi.useFakeTimers({ toFake: ['Date'] })
    try {
      vi.setSystemTime(new Date('2026-12-22T10:00:00Z'))
      act(() => graph.click(SAKURA.id))
      act(() => graph.click(SAKURA.id))
    } finally {
      vi.useRealTimers()
    }
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
  })

  // 24-Dec (owner: "when I click stay on same page then go in that target page, in that middle don't open any other pages")
  /** The connections of the pump, with the customer's chain answered only when `answer` is called. */
  async function slowChain() {
    let answer = (_: Response) => {}
    const fetch = await pumpIn3d()
    const plain = fetch.getMockImplementation()!
    fetch.mockImplementation((url: string, init?: RequestInit) => (url === lifecycleUrl([SAKURA])
      ? new Promise<Response>((resolve) => { answer = resolve }) : plain(url, init)))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const customers = await within(await waitFor(() => acrossBox())).findByRole('region', { name: 'Customers' })
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
    return { fetch, customers, answer: (response: Response) => act(async () => answer(response)) }
  }
  const OPENING = `Opening the chain of ${SAKURA.label}…`
  const sakuraCard = (customers: HTMLElement) => within(customers).getByRole('button', { name: SAKURA.label })

  it('a new chain from a card across: the connections stay while it is read (never the old chain), then straight to it', async () => {
    const { fetch, customers, answer } = await slowChain()
    const before = cards(lastGraph())
    fireEvent.doubleClick(sakuraCard(customers))
    await waitFor(() => expect(asked(fetch, lifecycleUrl([SAKURA]))).toBe(1))
    // while it is read: the same page - the connections, their cards, the pump's path and address; the card selected
    expect(screen.getByText(OPENING)).toHaveAttribute('role', 'status')
    expect(acrossBox()).toBeInTheDocument()
    expect(within(acrossBox()).getByRole('region', { name: 'Customers' })).toBeInTheDocument()
    expect(cards(lastGraph())).toEqual(before)
    expect(lastGraph().props.across?.anchor ?? PUMP.id).toBe(PUMP.id)
    expect(screen.getByRole('button', { name: 'Back to chain' })).toBeInTheDocument()
    expect(screen.queryByText('Reading the next stage…')).not.toBeInTheDocument()
    expect(stepsInAddress()).toEqual([PUMP.id])
    expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent(SAKURA.sub)
    // more double-clicks (the same card, another one, the button in its details) wait: one read only
    fireEvent.doubleClick(sakuraCard(customers))
    fireEvent.click(within(panel()).getByRole('button', { name: 'Start a new chain here ›' }))
    expect(asked(fetch, lifecycleUrl([SAKURA]))).toBe(1)
    expect(stepsInAddress()).toEqual([PUMP.id])

    await answer(new Response(JSON.stringify(SAKURA_CHAIN), { status: 200 }))
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(SAKURA.id))
    expect(screen.queryByRole('region', { name: `Connections of ${PUMP.label}` })).not.toBeInTheDocument()
    expect(screen.queryByText(OPENING)).not.toBeInTheDocument()
    expect(asked(fetch, lifecycleUrl([SAKURA]))).toBe(1)                             // the reply read is the one drawn
    act(() => window.history.back())                                                  // one entry: back at the pump
    await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id]))
    // 24-Dec: with its connections, as they were left (not the chain with the connections closed)
    await waitFor(() => expect(cards(lastGraph())).toEqual(before))
    expect(acrossBox()).toBeInTheDocument()
  })

  it('the new chain cannot be read: the connections stay with the error; Try again reads it, then the chain', async () => {
    const { fetch, customers, answer } = await slowChain()
    fireEvent.doubleClick(sakuraCard(customers))
    await waitFor(() => expect(asked(fetch, lifecycleUrl([SAKURA]))).toBe(1))
    await answer(new Response(JSON.stringify({ detail: 'The data cannot be read right now - please try again in a minute.' }), { status: 503 }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The data cannot be read right now')
    expect(within(acrossBox()).getByRole('region', { name: 'Customers' })).toBeInTheDocument()
    expect(lastGraph().ids()).toContain(SAKURA.id)
    expect(screen.queryByText(OPENING)).not.toBeInTheDocument()
    expect(stepsInAddress()).toEqual([PUMP.id])

    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(asked(fetch, lifecycleUrl([SAKURA]))).toBe(2))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(acrossBox()).toBeInTheDocument()
    await answer(new Response(JSON.stringify(SAKURA_CHAIN), { status: 200 }))
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(SAKURA.id))
  })

  it('Back to chain while the new chain is read: the chain is back, and the late reply opens nothing', async () => {
    const { fetch, customers, answer } = await slowChain()
    fireEvent.doubleClick(sakuraCard(customers))
    await waitFor(() => expect(asked(fetch, lifecycleUrl([SAKURA]))).toBe(1))
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(screen.queryByText(OPENING)).not.toBeInTheDocument()
    await answer(new Response(JSON.stringify(SAKURA_CHAIN), { status: 200 }))
    expect(stepsInAddress()).toEqual([PUMP.id])
    expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id])
    expect(screen.getByRole('button', { name: 'Show connections' })).toBeEnabled()
  })

  it('Back to chain and a new step close it; the reply is kept (asked once)', async () => {
    const fetch = await pumpIn3d()
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    expect(screen.queryByRole('region', { name: `Connections of ${PUMP.label}` })).not.toBeInTheDocument()
    await waitFor(() => expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))

    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))            // again: from the kept reply
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)
    fireEvent.click(within(acrossBox()).getByRole('button', { name: 'Close the connections' })) // the panel's own close
    await waitFor(() => expect(screen.queryByRole('region', { name: `Connections of ${PUMP.label}` })).not.toBeInTheDocument())

    // a band card selected: Show connections is of it (a BOM card's bands); going inside it closes the across
    fireEvent.click(within(panel()).getByRole('button', { name: ROTOR.label }))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const box = await waitFor(() => acrossBox(ROTOR.label))
    expect(await within(box).findByRole('region', { name: 'Used in' })).toHaveTextContent(MOTOR.label)
    expect(within(box).getByRole('region', { name: 'Supplied by' })).toHaveTextContent(MILL.label)
    await waitFor(() => expect(cards(lastGraph())).toEqual([PUMP.id, ROTOR.id, SEAL.id, `${PUMP.id}${ACROSS_COPY}`, MOTOR.id, MILL.id])) // the pump: its copy
    expect(screen.getByText(new RegExp(`Connections of ${ROTOR.label}: 3 cards`))).toBeInTheDocument()
    fireEvent.click(within(panel()).getByRole('button', { name: 'Go inside ›' }))
    await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id, ROTOR.id]))
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(ROTOR.id))
    expect(screen.queryByRole('region', { name: `Connections of ${ROTOR.label}` })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show connections' })).toBeInTheDocument()
  })

  it('an error: the error box with Try again, then the list', async () => {
    let tries = 0
    await pumpIn3d(acrossReplies({
      [nodeUrl(PUMP)]: () => {
        tries += 1
        return tries === 1 ? { status: 503, body: { detail: 'The data cannot be read right now - please try again in a minute.' } }
          : { body: PUMP_ACROSS }
      },
    }))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const alert = await within(panel()).findByRole('alert')
    expect(alert).toHaveTextContent('The data cannot be read right now')
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await within(acrossBox()).findByRole('region', { name: 'Customers' })).toBeInTheDocument()
    expect(tries).toBe(2)
  })

  it('nothing across: a short line, never an empty panel', async () => {
    await pumpIn3d(acrossReplies({ [nodeUrl(PUMP)]: { body: { ...PUMP_ACROSS, neighbours: [], edges: [] } } }))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    expect(await within(acrossBox()).findByText('No connections for this card.')).toBeInTheDocument()
    expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id])
  })

  it('the 2D drawing never gets the cards across, and no word says where the data comes from', async () => {
    const fetch = await pumpIn3d()
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await within(await waitFor(() => acrossBox())).findByRole('region', { name: 'Customers' })
    expect(document.body.textContent ?? '').not.toMatch(/\b(demo|simulated|synthetic|sample data|generated|real data)\b/i)
    fireEvent.click(screen.getByRole('button', { name: '2D view' }))                  // the connections close with 3D
    await waitFor(() => expect(screen.queryByRole('region', { name: `Connections of ${PUMP.label}` })).not.toBeInTheDocument())
    expect(asked(fetch, lifecycleUrl([PUMP]))).toBe(1)
  })
})

describe('the 5 biggest first, "+5 more" and the search (graphAcrossData)', () => {
  const all = acrossView(MANY_ACROSS, PUMP.id)
  const customers = all.groups[0]

  it('each band its first 5, "5 of N"; a band with 5 or fewer whole; the tile adds at most 5', () => {
    const view = shownAcross(all)
    expect(view.groups.map((group) => [group.title, group.shown, group.total, group.more])).toEqual([
      ['Customers', 5, 27, 5], ['Sales people', 5, 7, 2], ['States / countries', 5, 5, 0], ['Categories', 1, 1, 0]])
    expect(view.nodes).toHaveLength(16)
    expect(shownAcross(all, { [all.groups[1].key]: 5 }).groups[1]).toMatchObject({ shown: 7, more: 0 })
  })

  it('a card has the amount of its link, or none - its own total stays apart', () => {
    expect(customers.cards[0].node).toMatchObject({ amount: 5900000, invoices: 2 })
    expect(customers.cards[0].own.amount).toBe(59000000)
    const page = acrossView(PUMP_ACROSS, PUMP.id).groups[2].cards[0]
    expect([page.node.amount, page.node.amount_text]).toEqual([null, ''])
  })

  it('a found card joins its band once; a full band (25) gives up its smallest card, never the selected one', () => {
    const card = acrossView(foundReply([BUYERS[26]]), PUMP.id).groups[0].cards[0]
    const found = [{ group: customers.key, card }]
    expect(shownAcross(all, {}, found).groups[0]).toMatchObject({ shown: 6, total: 27, more: 5, left: 0 })
    const more = { [customers.key]: 40 }
    const full = shownAcross(all, more).groups[0]
    expect(full).toMatchObject({ shown: 25, total: 27, more: 0, left: 2 })
    expect(makeRoom(shownAcross(all).groups[0], null)).toBeNull()                           // room left: none goes
    expect(makeRoom(full, null)).toBe(BUYERS[24].id)
    expect(makeRoom(full, BUYERS[24].id)).toBe(BUYERS[23].id)
    const after = shownAcross(all, more, found, [BUYERS[23].id]).groups[0]
    expect(after).toMatchObject({ shown: 25, total: 27, left: 2 })
    const ids = after.cards.map((one) => one.node.id)
    expect(ids).toEqual([...BUYERS.slice(0, 23), BUYERS[24], BUYERS[26]].map((one) => one.id))
  })

  it('many products: category cards that add up to the band, no chain and no connections of their own; one open: its products', () => {
    const plain = acrossView(SAKURA_ACROSS, SAKURA.id)
    const closed = byCategory(plain, SAKURA_ACROSS, SAKURA.id)
    const band = closed.groups[0]
    expect([band.title, band.type, band.cards.length, band.within?.products]).toEqual(['Product categories', 'category', 3, 280])
    expect(band.amount).toBe(CATEGORIES.reduce((sum, one) => sum + one.amount, 0))
    for (const { node: one } of band.cards) {
      expect(isCategoryCard(one.id)).toBe(true)
      expect(one.id).not.toBe(`category:${one.key}`)
      expect([canStartChain(one), canDrillAcross(one)]).toEqual([false, false])
    }
    const open = byCategory(plain, SAKURA_ACROSS, SAKURA.id, 'Trochoid pumps', productsReply(PUMPS, 210))
    expect(open.groups[0]).toMatchObject({ title: 'Products in Trochoid pumps', type: 'product', total: 210 })
    expect(shownAcross(open).groups[0]).toMatchObject({ shown: 5, more: 5 })
    expect(open.groups.slice(1)).toEqual(plain.groups.slice(1))                              // the other bands as they were
  })

  it('the words of the empty search box fit the bands', () => {
    expect(findWords(all.groups)).toBe('Find a customer, sales person…')
    expect(findWords(acrossView({ ...ROTOR_ACROSS, neighbours: [MILL] }, ROTOR.id).groups)).toBe('Find a supplier…')
  })

  it('the layout keeps a place for the tile, after the last card and clear of every card', () => {
    const ids = ['a', 'b', 'c', 'd', 'e']
    const sizes = new Map([...ids, `${MORE}k`].map((id) => [id, { w: 100, up: 16, down: 60 }]))
    const plan = acrossLayout([{ key: 'k', title: 'Customers', ids, total: 27, more: 5 }], sizes, { side: 90, up: 34, down: 84 },
      { width: 1100, height: 640 }, (caption) => caption.length * 7)
    expect(plan.heads[0].caption).toBe('Customers · 5 of 27')
    const tile = plan.spots.get(`${MORE}k`)!
    for (const id of ids) {
      const spot = plan.spots.get(id)!
      expect(Math.abs(spot.x - tile.x) >= 100 || Math.abs(spot.y - tile.y) >= 76).toBe(true)
    }
  })
})

describe('no card, heading or tile covers another (acrossPicture)', () => {
  const ANCHOR = { side: 95, up: 35, down: 85 }
  // the bands of each anchor type: the big one takes n cards, the others as many as these cards usually have
  const ANCHORS: Record<string, (n: number) => AcrossGroup3D[]> = {
    customer: (n) => [band('Products in Trochoid pumps', n, 210, true), band('Sales people', 1, 1), band('States / countries', 1, 1), band('Sale types', 2, 2)],
    product: (n) => [band('Customers', n, 440), band('Sales people', 5, 29), band('States / countries', 5, 20), band('Categories', 1, 1), band('Document pages', 2, 2)],
    category: (n) => [band('Products', n, 552), band('Customers', n, 2544), band('Sales people', n, 30), band('Document pages', 4, 4)],
    'sales person, state, sale type': (n) => [band('Customers', n, 3198), band('Product categories', 5, 5)],
    'sales person, state, sale type, a category open': (n) => [band('Customers', n, 3198), band('Products in Hydraulic motors', n, 542, true)],
    'sales person with few products': (n) => [band('Customers', n, 207), band('Products', n, 25)],
    supplier: (n) => [band('Supplies purchased parts and consumables', n, 339)],
    item: (n) => [band('Parts it contains', 5, 8), band('Used in products and assemblies', n, 60), band('Supplier and subcontractor', 2, 2)],
  }
  function band(title: string, n: number, total: number, back = false): AcrossGroup3D {
    const rest = total - n
    return { key: title, title, total, back, ids: Array.from({ length: n }, (_, i) => `${title}-${i}`),
      more: n < 25 ? Math.min(5, rest) : 0, left: n < 25 ? 0 : rest }
  }
  const check = (groups: AcrossGroup3D[], view: { width: number; height: number; screen?: boolean }) => {
    const picture = acrossPicture(groups, ANCHOR, view, (caption) => caption.length * 6.5)
    const { plan } = picture
    const sizes = chipSizes(groups, picture.chip)
    const boxes = [[-ANCHOR.side, ANCHOR.side, -ANCHOR.down, ANCHOR.up],
      ...[...plan.spots].map(([id, at]) => {
        const size = sizes.get(id)!
        return [at.x - size.w / 2, at.x + size.w / 2, at.y - size.down, at.y + size.up]
      }),
      ...plan.heads.map((head) => [head.x, head.x + head.width, head.y - ACROSS_HEAD / 2, head.y + ACROSS_HEAD / 2])]
    boxes.forEach((box, i) => boxes.slice(i + 1).forEach((other) => expect(overlap(box, other)).toBe(false)))
    // all of it in the drawing, clear of the zoom buttons, once the camera stands back by the scale
    const back = Math.max(1, plan.scale)
    expect((plan.box.right - plan.box.left) / back).toBeLessThanOrEqual(view.width - 2 * FIT_PAD - ZOOM_ROOM + 0.01)
    expect((plan.box.top - plan.box.bottom) / back).toBeLessThanOrEqual(picture.height - 2 * FIT_PAD + 0.01)
    expect(back).toBeLessThanOrEqual(1.25)                                                    // never smaller than 80 %
    expect(plan.spots.size).toBe(groups.reduce((sum, one) => sum + one.ids.length + (one.more ? 1 : 0) + (one.back ? 1 : 0), 0))
    return picture
  }
  const VIEWS = { page: { width: 970, height: 552 }, 'full screen': { width: 1500, height: 900, screen: true } }

  for (const [type, groups] of Object.entries(ANCHORS)) {
    for (const [name, view] of Object.entries(VIEWS)) {
      it(`${type}, ${name}: 5, 10, 15, 20 and 25 cards`, () => {
        for (const n of [5, 10, 15, 20, 25]) check(groups(n), view)
      })
    }
  }

  it('every band of a product at the cap, on the page: still clear of each other', () => {
    check([band('Customers', 25, 440), band('Sales people', 25, 29), band('States / countries', 20, 20), band('Categories', 1, 1)], VIEWS.page)
  })

  it('a small group keeps the page\'s height; a big one makes the drawing taller, not the cards small', () => {
    expect(check([band('Customers', 5, 40)], VIEWS.page).height).toBe(552)
    const big = check(ANCHORS.customer(25), VIEWS.page)
    expect(big.height).toBeGreaterThan(552)
    expect(big.plan.scale).toBeLessThanOrEqual(1.02)
  })

  it('a name: whole on up to two lines, broken between words; only a longer one is cut', () => {
    const fits = (text: string) => text.length <= 20
    expect(wrapName('Sakura Pump Japan Co., Ltd.', fits)).toEqual(['Sakura Pump Japan', 'Co., Ltd.'])
    expect(wrapName('Short', fits)).toEqual(['Short'])
    expect(wrapName('A2VK28MAOR4G1PE1-SO2-A10VSO-25X', fits)).toEqual(['A2VK28MAOR4G1PE1-SO2', '-A10VSO-25X'])
    const cut = wrapName('Tejas Metal Works Private Limited Export Division', fits)
    expect(cut).toHaveLength(2)
    expect(cut[1]).toMatch(/…$/)
    expect(cut.every(fits)).toBe(true)
  })
})

describe('"+5 more" and the search on the page', () => {
  const findUrl = (q: string) => `${nodeUrl(PUMP)}&q=${q}`
  const many = (extra: Replies = {}) => acrossReplies({ [nodeUrl(PUMP)]: { body: MANY_ACROSS }, ...extra })
  const headings = (graph: FakeForceGraph) => words(graph).filter((sprite: Sprite) => sprite.userData.head).map((sprite: Sprite) => sprite.userData.text)
  const band = (title: string) => within(acrossBox()).getByRole('region', { name: title })
  const customerTile = `${MORE}BOUGHT|customer`
  const ids = (list: GraphNode[]) => list.map((one) => one.id)
  const buyersIn = (graph: FakeForceGraph) => cards(graph).filter((id: string) => id.startsWith('customer:'))

  async function open(replies = many()) {
    const fetch = await pumpIn3d(replies)
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(cards(lastGraph())).toContain(BUYERS[0].id))
    return { fetch, graph: lastGraph() }
  }

  it('the cards show the amount of their link, 5 of each band in the order asked for, the count in the hint', async () => {
    const { graph } = await open()
    expect(cards(graph).slice(3)).toEqual([...ids(BUYERS.slice(0, 5)), ...ids(SELLERS.slice(0, 5)), ...ids(STATES), TROCHOID.id])
    expect(headings(graph)).toEqual(['Customers · 5 of 27', 'Sales people · 5 of 7', 'States / countries · 5', 'Categories · 1'])
    expect(textOf(graph, BUYERS[0].id)).toContain('INR 59 L')                              // its link, not its own 5.9 Cr
    expect(textOf(graph, BUYERS[0].id)).not.toContain('Cr')
    expect(graph.props.nodeLabel(graph.node(BUYERS[0].id))).not.toContain('590,00,000')
    expect(screen.getByText(/Connections of TP-120 trochoid pump: 16 of 40 cards/)).toBeInTheDocument()
    expect(tiles(graph).map((id: string) => textOf(graph, id))).toEqual(['+5 more', '+2 more'])
    // the card's details: the link's amount, and its own total under its own name
    act(() => graph.click(BUYERS[0].id))
    const details = await within(panel()).findByRole('region', { name: 'Card details' })
    expect(details).toHaveTextContent('Net sales of this linklink Buyer 01')
    expect(details).toHaveTextContent('Total net sales590,00,000.00')
  })

  it('the tile in 3D adds 5, no chain, no details, not told as a card; the panel is in step; at 25 both go, for the search', async () => {
    const { fetch, graph } = await open()
    const told = () => screen.getAllByRole('img').map((one) => one.getAttribute('aria-label') ?? '').join(' ')
    expect(told()).toContain('17 nodes')                                                    // the pump and its 16 cards
    vi.useFakeTimers({ toFake: ['Date'] })
    try {
      vi.setSystemTime(new Date('2026-12-23T10:00:00Z'))
      act(() => graph.click(customerTile))
      act(() => graph.click(customerTile))                                                  // a double-click: once
    } finally {
      vi.useRealTimers()
    }
    await waitFor(() => expect(buyersIn(graph)).toEqual(ids(BUYERS.slice(0, 10))))
    expect(stepsInAddress()).toEqual([PUMP.id])
    expect(within(panel()).queryByRole('region', { name: 'Card details' })).toBeNull()
    expect(headings(graph)[0]).toBe('Customers · 10 of 27')
    expect(band('Customers')).toHaveTextContent('10 of 27')
    expect(screen.getByText(/: 21 of 40 cards/)).toBeInTheDocument()

    // from the panel: up to 25, nothing asked of the server; then the short line instead of the button and the tile
    const branches = () => graph.data.links.filter((link: Link) => link.edge.id.includes('|BOUGHT|'))
    expect(branches()).toEqual([])                                                            // 24-Dec: no line to a card
    const before = fetch.mock.calls.length
    for (const count of [15, 20, 25]) {
      fireEvent.click(within(band('Customers')).getByRole('button', { name: /^Show \d more/ }))
      await waitFor(() => expect(buyersIn(graph)).toHaveLength(count))
    }
    expect(fetch.mock.calls.length).toBe(before)
    expect(headings(graph)[0]).toBe('Customers · 25 of 27 · Search to find the other 2')
    expect(tiles(graph)).toEqual([`${MORE}HANDLED_BY|sales_person`])
    expect(within(band('Customers')).queryByRole('button', { name: /^Show/ })).toBeNull()
    expect(band('Customers')).toHaveTextContent('Search to find the other 2')
    expect(within(band('Sales people')).getByRole('button', { name: 'Show 2 more: Sales people' })).toBeInTheDocument()
    expect(screen.getByText(/: 36 of 40 cards/)).toBeInTheDocument()
    // nor with so many cards, hovered or selected: only the trunks
    act(() => graph.hover(BUYERS[3].id))
    expect(branches()).toEqual([])
    act(() => graph.hover(null))
    act(() => graph.click(BUYERS[7].id))
    await waitFor(() => expect(within(panel()).getByRole('region', { name: 'Card details' })).toBeInTheDocument())
    expect(graph.data.links.filter((link: Link) => shown(graph, link)).every((link: Link) => link.trunk)).toBe(true)

    // Back to chain and again: 5 of each
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(cards(graph)).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(tiles(graph)).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(buyersIn(graph)).toEqual(ids(BUYERS.slice(0, 5))))
    expect(band('Customers')).toHaveTextContent('5 of 27')
  })

  it('with motion: the cards shown move over at full strength, only the new ones pop in', async () => {
    const { frame, waiting } = byHand()
    await pumpIn3d(many())
    const graph = lastGraph()
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(waiting.size).toBeGreaterThan(0))
    frame(16)
    frame(GATHER_TOTAL * 2)
    await waitFor(() => expect(cards(graph)).toContain(BUYERS[0].id))
    frame(16)
    frame(ACROSS_MS * 2)
    const before = spotOf(graph, SELLERS[0].id)
    act(() => graph.click(customerTile))
    await waitFor(() => expect(buyersIn(graph)).toHaveLength(10))
    expect(spotOf(graph, SELLERS[0].id)).toEqual(before)                                   // starts where it was
    expect(opacityOf(graph, BUYERS[0].id)).toBe(1)
    expect(opacityOf(graph, BUYERS[5].id)).toBe(0)
    frame(16)
    frame(ACROSS_MS * 2)
    expect(opacityOf(graph, BUYERS[5].id)).toBe(1)
    expect(graph.node(BUYERS[5].id).fx).toBeUndefined()
    // no two cards on one place
    const spots = cards(graph).slice(3).map((id: string) => spotOf(graph, id)).map((spot: { x: number; y: number }) => `${spot.x.toFixed(2)},${spot.y.toFixed(2)}`)
    expect(new Set(spots).size).toBe(21)
  })

  it('the search: a customer past the first 25 is found, joins the drawing once and shows its details; cleared: the bands again', async () => {
    const { graph } = await open(many({ [findUrl('buyer+27')]: { body: foundReply([BUYERS[26]]) }, [findUrl('buyer+26')]: { body: foundReply([BUYERS[25]]) }, [findUrl('zzz')]: { body: foundReply([]) } }))
    const box = within(acrossBox()).getByRole('searchbox', { name: `Find a connection of ${PUMP.label} by name or code` })
    expect(box).toHaveAttribute('placeholder', 'Find a customer, sales person…')
    fireEvent.change(box, { target: { value: 'zzz' } })
    expect(await within(acrossBox()).findByText('No match for "zzz".')).toBeInTheDocument()
    fireEvent.change(box, { target: { value: 'buyer 27' } })
    const result = await within(acrossBox()).findByRole('button', { name: BUYERS[26].label })
    expect(within(acrossBox()).getAllByRole('region')).toHaveLength(1)                     // the results only
    expect(band('Customers')).toHaveTextContent('INR 33 L · 2 invoices')
    fireEvent.click(result)
    await waitFor(() => expect(buyersIn(graph)).toEqual(ids([...BUYERS.slice(0, 5), BUYERS[26]])))
    expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent(BUYERS[26].label)
    expect(headings(graph)[0]).toBe('Customers · 6 of 27')
    expect(textOf(graph, customerTile)).toBe('+5 more')
    fireEvent.click(within(acrossBox()).getByRole('button', { name: BUYERS[26].label }))   // again: not twice
    expect(buyersIn(graph)).toHaveLength(6)

    fireEvent.change(box, { target: { value: '' } })
    expect(band('Customers')).toHaveTextContent('6 of 27')
    expect(band('Sales people')).toBeInTheDocument()
    for (const count of [11, 16, 21, 25]) {                                                 // the found one stays, once
      fireEvent.click(within(band('Customers')).getByRole('button', { name: /^Show \d more/ }))
      await waitFor(() => expect(buyersIn(graph)).toHaveLength(count))
    }
    expect(buyersIn(graph)).toEqual(ids([...BUYERS.slice(0, 24), BUYERS[26]]))
    // full: another one found takes the place of the smallest card - Buyer 27 is selected, so Buyer 24 goes
    fireEvent.change(box, { target: { value: 'buyer 26' } })
    fireEvent.click(await within(acrossBox()).findByRole('button', { name: BUYERS[25].label }))
    await waitFor(() => expect(buyersIn(graph)).toEqual(ids([...BUYERS.slice(0, 23), BUYERS[26], BUYERS[25]])))
    expect(headings(graph)[0]).toBe('Customers · 25 of 27 · Search to find the other 2')
    fireEvent.change(box, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(cards(graph)).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(buyersIn(graph)).toEqual(ids(BUYERS.slice(0, 5))))          // the found card gone too
    expect(within(acrossBox()).getByRole('searchbox')).toHaveValue('')
  })

  it('a late answer to an older text is ignored; no search box when no band has more than 5', async () => {
    let late = (_: Response) => {}
    const { fetch } = await open(many({ [findUrl('new')]: { body: foundReply([BUYERS[1]]) } }))
    const plain = fetch.getMockImplementation()!
    fetch.mockImplementation((url: string, init?: RequestInit) => (url === findUrl('old')
      ? new Promise<Response>((resolve) => { late = resolve }) : plain(url, init)))
    const box = within(acrossBox()).getByRole('searchbox')
    fireEvent.change(box, { target: { value: 'old' } })
    await waitFor(() => expect(asked(fetch, findUrl('old'))).toBe(1))
    fireEvent.change(box, { target: { value: 'new' } })
    await within(acrossBox()).findByRole('button', { name: BUYERS[1].label })
    await act(async () => late(new Response(JSON.stringify(foundReply([BUYERS[9]])), { status: 200 })))
    expect(within(acrossBox()).queryByRole('button', { name: BUYERS[9].label })).toBeNull()
    expect(within(acrossBox()).getByRole('button', { name: BUYERS[1].label })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    fireEvent.click(within(panel()).getByRole('button', { name: ROTOR.label }))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await within(await waitFor(() => acrossBox(ROTOR.label))).findByRole('region', { name: 'Used in' })
    expect(within(acrossBox(ROTOR.label)).queryByRole('searchbox')).toBeNull()
  })

  it('a card of the chain that is a connection too: its link\'s numbers while shown, its own total back in the chain', async () => {
    const own = node('customer', '14', 'Sakura Pumps', { sub: 'Pune', amount: 257000000, amount_text: '25,70,00,000.00' })
    const chain = acrossReplies({
      [lifecycleUrl([PUMP])]: { body: { ...(acrossReplies()[lifecycleUrl([PUMP])] as { body: object }).body, neighbours: [own],
        edges: [{ id: 'x', source: PUMP.id, target: own.id, type: 'BOM_PARTS' }] } },
      [nodeUrl(PUMP)]: { body: { ...PUMP_ACROSS, neighbours: [own], edges: [{ ...PUMP_ACROSS.edges[0], amount: 69000000, amount_text: '6,90,00,000.00' }] } },
    })
    fakeFetch(chain)
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(guidedAddress([PUMP.id]), <GraphPage />)
    await waitFor(() => expect(lastGraph()?.ids()).toEqual([PUMP.id, own.id]))
    const graph = lastGraph()
    expect(textOf(graph, own.id)).toContain('INR 25.7 Cr')
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const copy = `${own.id}${ACROSS_COPY}`
    await waitFor(() => expect(cards(graph)).toContain(copy))
    expect(textOf(graph, copy)).toContain('INR 6.9 Cr · 3 invoices')
    expect(drawnOf(graph, own.id).visible).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
    await waitFor(() => expect(graph.ids()).toEqual([PUMP.id, own.id]))
    expect(textOf(graph, own.id)).toContain('INR 25.7 Cr')
  })
})

describe('what a sales person, state and sale type sell: after the customers, by category first', () => {
  const SELLING = [[SELLERS[0], 'HANDLED_BY'], [STATES[0], 'IN_STATE'], [node('sale_type', 'Domestic', 'Domestic'), 'BUYS_AS']] as const
  for (const [seller, edgeType] of SELLING) {
    const sells = (cards: GraphNode[], total: number): GraphNodeReply => ({ ...productsReply(cards, total), node: seller,
      edges: productsReply(cards, total).edges.map((one) => ({ ...one, id: `${seller.id}|${one.target}`, source: seller.id })) })
    const products = sells(PUMPS, 280)
    const across: GraphNodeReply = { ...products, neighbours: [...BUYERS.slice(0, 25), ...PUMPS],
      edges: [...BUYERS.slice(0, 25).map((one) => ({ id: `${one.id}|${seller.id}`, source: one.id, target: seller.id, type: edgeType, amount: 1000 })), ...products.edges],
      groups: [{ edge: edgeType, type: 'customer', shown: 25, total: 207 }, { edge: 'BOUGHT', type: 'product', shown: 25, total: 280, categories: CATEGORIES }] }

    it(`${seller.type}: category cards, one opened in place with "+5 more", and back`, async () => {
      fakeFetch(acrossReplies({
        [lifecycleUrl([seller])]: { body: { ...SAKURA_CHAIN, node: seller, path: [seller] } }, [nodeUrl(seller)]: { body: across },
        [`${nodeUrl(seller)}&band=product&category=Trochoid+pumps`]: { body: sells(PUMPS, 210) },
      }))
      window.localStorage.setItem('mi.graphView', '3d')
      renderAt(guidedAddress([seller.id]), <GraphPage />)
      await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(seller.id))
      fireEvent.click(await screen.findByRole('button', { name: 'Show connections' }))
      const card = 'within|BOUGHT|product|Trochoid pumps'
      await waitFor(() => expect(cards(lastGraph())).toContain(card))
      const graph = lastGraph()
      const heads = () => words(graph).filter((sprite: Sprite) => sprite.userData.head).map((sprite: Sprite) => sprite.userData.text)
      const box = acrossBox(seller.label)
      expect(heads()).toEqual([expect.stringMatching(/^Customers.* · 5 of 207$/), 'Product categories · 3'])
      expect(textOf(graph, card)).toBe('Trochoid pumps\n210 products · INR 8 Cr')
      expect(box).toHaveTextContent('280 products in 3 categories')
      const facts = screen.getByRole('region', { name: 'Top card details' })                 // the panel: the same counts
      expect(facts).toHaveTextContent('Customers207')
      expect(facts).toHaveTextContent('Products280')
      act(() => graph.click(card))
      await waitFor(() => expect(heads()[1]).toBe('Products in Trochoid pumps · 5 of 210'))
      expect(stepsInAddress()).toEqual([seller.id])
      act(() => graph.click(`${MORE}BOUGHT|product|in|Trochoid pumps`))
      await waitFor(() => expect(heads()[1]).toBe('Products in Trochoid pumps · 10 of 210'))
      act(() => graph.click(`${BACK}BOUGHT|product|in|Trochoid pumps`))
      await waitFor(() => expect(heads()[1]).toBe('Product categories · 3'))
    })

    it(`${seller.type}: 25 products or fewer come directly, without 'Bought' beside the heading`, () => {
      const few = { ...sells(PUMPS.slice(0, 8), 8) }
      const view = byCategory(acrossView(few, seller.id), few, seller.id)
      expect(view.groups.map((one) => [one.title, one.link, one.total])).toEqual([['Products', '', 8]])
    })
  }
})

describe('a customer with many products: by category first', () => {
  const inUrl = (category: string) => `${nodeUrl(SAKURA)}&band=product&category=${category.replace(/ /g, '+')}`
  const findUrl = (q: string) => `${nodeUrl(SAKURA)}&q=${q}`
  const card = (name: string) => `within|BOUGHT|product|${name}`
  const replies = (extra: Replies = {}) => acrossReplies({
    [lifecycleUrl([SAKURA])]: { body: SAKURA_CHAIN }, [nodeUrl(SAKURA)]: { body: SAKURA_ACROSS },
    [inUrl('Trochoid pumps')]: { body: productsReply(PUMPS, 210) }, [inUrl('Hydraulic motors')]: { body: productsReply(MOTORS, 60) },
    ...extra,
  })
  const box = () => acrossBox(SAKURA.label)
  const headings = (graph: FakeForceGraph) => words(graph).filter((sprite: Sprite) => sprite.userData.head).map((sprite: Sprite) => sprite.userData.text)

  async function open(extra: Replies = {}) {
    const fetch = fakeFetch(replies(extra))
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(SAKURA.id))
    fireEvent.click(await screen.findByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(cards(lastGraph())).toContain(card('Trochoid pumps')))
    return { fetch, graph: lastGraph() }
  }

  it('category cards, one opened in place by a click, "+5 more" within it, and back - never a chain', async () => {
    const { fetch, graph } = await open()
    expect(headings(graph)[0]).toBe('Product categories · 3')
    expect(textOf(graph, card('Trochoid pumps'))).toBe('Trochoid pumps\n210 products · INR 8 Cr')
    expect(cards(graph).some((id: string) => id.startsWith('product:'))).toBe(false)
    expect(box()).toHaveTextContent('280 products in 3 categories')
    expect(screen.getByText(/a category card opens its products/)).toBeInTheDocument()
    expect(within(box()).getByRole('searchbox')).toHaveAttribute('placeholder', 'Find a product, sales person…')

    vi.useFakeTimers({ toFake: ['Date'] })
    try {
      vi.setSystemTime(new Date('2026-12-23T10:00:00Z'))
      act(() => graph.click(card('Trochoid pumps')))
      act(() => graph.click(card('Trochoid pumps')))                                       // a double-click: the same
    } finally {
      vi.useRealTimers()
    }
    await waitFor(() => expect(cards(graph)).toContain(PUMPS[0].id))
    expect(stepsInAddress()).toEqual([SAKURA.id])
    expect(asked(fetch, inUrl('Trochoid pumps'))).toBe(1)
    expect(cards(graph).filter((id: string) => id.startsWith('product:'))).toEqual(PUMPS.slice(0, 5).map((one) => one.id))
    expect(cards(graph).some(isCategoryCard)).toBe(false)
    expect(headings(graph)[0]).toBe('Products in Trochoid pumps · 5 of 210')
    act(() => graph.click(`${MORE}BOUGHT|product|in|Trochoid pumps`))
    await waitFor(() => expect(headings(graph)[0]).toBe('Products in Trochoid pumps · 10 of 210'))

    // back by the tile; the other category; back by the panel
    const back = `${BACK}BOUGHT|product|in|Trochoid pumps`
    expect(textOf(graph, back)).toBe('‹ All categories')
    act(() => graph.click(back))
    await waitFor(() => expect(headings(graph)[0]).toBe('Product categories · 3'))
    fireEvent.keyDown(within(box()).getByRole('button', { name: 'Hydraulic motors' }), { key: 'Enter' })
    await waitFor(() => expect(cards(graph)).toContain(MOTORS[0].id))
    expect(stepsInAddress()).toEqual([SAKURA.id])
    expect(cards(graph)).not.toContain(PUMPS[0].id)                                          // one open at a time
    fireEvent.click(within(box()).getByRole('button', { name: 'All categories' }))
    await waitFor(() => expect(cards(graph)).toContain(card('GCI')))
    act(() => graph.click(card('Trochoid pumps')))                                         // again: from the kept reply
    await waitFor(() => expect(cards(graph)).toContain(PUMPS[0].id))
    expect(asked(fetch, inUrl('Trochoid pumps'))).toBe(1)
  })

  it('the keyboard goes on from the band after a category opens and closes', async () => {
    await open()
    const row = within(box()).getByRole('button', { name: 'Trochoid pumps' })
    row.focus()
    fireEvent.keyDown(row, { key: ' ' })
    await waitFor(() => expect(within(box()).getByRole('button', { name: 'All categories' })).toHaveFocus())
    fireEvent.click(within(box()).getByRole('button', { name: 'All categories' }))
    await waitFor(() => expect(within(box()).getByRole('button', { name: 'Trochoid pumps' })).toHaveFocus())
  })

  it('the search: a product opens its category and joins it; a category found opens too', async () => {
    const late = node('product', '999', 'Rare pump', { category: 'Trochoid pumps' })
    const { graph } = await open({ [findUrl('rare')]: { body: productsReply([late], 1) }, [findUrl('motor')]: { body: productsReply([], 0) } })
    const search = within(box()).getByRole('searchbox')
    fireEvent.change(search, { target: { value: 'rare' } })
    fireEvent.click(await within(box()).findByRole('button', { name: 'Rare pump' }))
    await waitFor(() => expect(cards(graph)).toContain(late.id))
    expect(headings(graph)[0]).toBe('Products in Trochoid pumps · 6 of 210')
    expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent('Rare pump')
    fireEvent.change(search, { target: { value: 'motor' } })
    fireEvent.click(await within(box()).findByRole('button', { name: 'Hydraulic motors' }))
    await waitFor(() => expect(headings(graph)[0]).toBe('Products in Hydraulic motors · 5 of 60'))
    expect(search).toHaveValue('')
  })

  it('a category that cannot be read: its words, the categories stay, a click tries again', async () => {
    let tries = 0
    const { graph } = await open({ [inUrl('Trochoid pumps')]: () => (++tries === 1 ? { status: 503, body: { detail: 'Not now.' } } : { body: productsReply(PUMPS, 210) }) })
    act(() => graph.click(card('Trochoid pumps')))
    expect(await within(box()).findByRole('alert')).toHaveTextContent('Not now.')
    expect(cards(graph)).toContain(card('GCI'))
    fireEvent.click(within(box()).getByRole('button', { name: 'Trochoid pumps' }))
    await waitFor(() => expect(cards(graph)).toContain(PUMPS[0].id))
    expect(within(box()).queryByRole('alert')).toBeNull()
  })
})

// 24-Dec (owner: "when I got no RM assigned, add a back button from there, because the main back came totally out -
// it should go to the previous page"; "sometimes it goes stuck, blank comes when I click so many across")
describe('Back from a chain opened out of the connections, and a drawing that stops', () => {
  const STOPS = reply([SAKURA], null, [], { stage_index: 1, reason: { title: 'No RFQ for this customer', text: 'No RFQ with a bill of materials was recorded.' } })
  const CONNECTIONS = `↩ Back to the connections of ${PUMP.label}`
  /** The pump's connections, then the customer's chain from its card across. */
  async function fromConnections(sakura: GraphLifecycleReply) {
    const fetch = await pumpIn3d(acrossReplies({ [lifecycleUrl([SAKURA])]: { body: sakura } }))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const customers = await within(await waitFor(() => acrossBox())).findByRole('region', { name: 'Customers' })
    fireEvent.doubleClick(within(customers).getByRole('button', { name: SAKURA.label }))
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
    return fetch
  }
  const connectionsBack = async () => {
    await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id]))
    expect(within(await waitFor(() => acrossBox())).getByRole('region', { name: 'Customers' })).toBeInTheDocument()
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
    expect(screen.getAllByRole('button', { name: 'Back to chain' }).length).toBeGreaterThan(0)
  }

  it('the chain stops on its first card: Back returns to the connections it was opened from, asked once', async () => {
    const fetch = await fromConnections(STOPS)
    const card = await screen.findByRole('region', { name: 'Why the chain stops here' })
    expect(within(card).getByRole('button', { name: 'Browse' })).toBeInTheDocument()
    fireEvent.click(within(card).getByRole('button', { name: CONNECTIONS }))
    await connectionsBack()
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)
    expect(asked(fetch, lifecycleUrl([PUMP]))).toBe(1)
    // from there Back goes on as ever: the connections close, then the Browse start page
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    await waitFor(() => expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeInTheDocument()
  })

  it('the page\'s own Back on that chain returns to the connections too, with "+5 more" as it was left', async () => {
    const fetch = fakeFetch(acrossReplies({ [nodeUrl(PUMP)]: { body: MANY_ACROSS }, [lifecycleUrl([BUYERS[0]])]: { body: reply([BUYERS[0]], 'RFQS', [node('rfq', 'RFQ-9', 'RFQ-9')]) } }))
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(guidedAddress([PUMP.id]), <GraphPage />)
    await waitFor(() => expect(lastGraph()?.ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const customers = await within(await waitFor(() => acrossBox())).findByRole('region', { name: 'Customers' })
    fireEvent.click(within(customers).getByRole('button', { name: /^Show 5 more/ }))
    await waitFor(() => expect(lastGraph().ids()).toContain(BUYERS[9].id))
    fireEvent.doubleClick(within(customers).getByRole('button', { name: BUYERS[0].label }))
    await waitFor(() => expect(stepsInAddress()).toEqual([BUYERS[0].id]))
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(BUYERS[0].id))
    const back = screen.getByRole('button', { name: '↩ Back' })
    expect(back).toHaveAttribute('title', `Back to the connections of ${PUMP.label}`)
    fireEvent.click(back)
    await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id]))
    await waitFor(() => expect(lastGraph().ids()).toContain(BUYERS[9].id))             // the 10 customers shown then
    expect(acrossBox()).toBeInTheDocument()
    expect(asked(fetch, nodeUrl(PUMP))).toBe(1)
  })

  it('28-Dec: a double-click on the card in the middle goes straight back to the connections it came from, also from its own connections; from none: they stay', async () => {
    const wait = () => act(() => new Promise((done) => { window.setTimeout(done, 700) })) // (past the quiet time of a double-click)
    const twice = (id: string) => act(() => { lastGraph().click(id); lastGraph().click(id) })
    await fromConnections(reply([SAKURA], 'RFQS', [node('rfq', 'RFQ-9', 'RFQ-9')]))
    await waitFor(() => expect(lastGraph().ids()).toEqual([SAKURA.id, 'rfq:RFQ-9']))
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(screen.getAllByRole('button', { name: 'Back to chain' }).length).toBeGreaterThan(0))
    await wait()
    twice(SAKURA.id)
    await connectionsBack()
    expect(stepsInAddress()).toEqual([PUMP.id])
    await wait()
    twice(PUMP.id) // opened from no connections: they stay
    await wait()
    await connectionsBack()
    expect(stepsInAddress()).toEqual([PUMP.id])
  })

  // 28-Dec (owner: "when I click the RFQ it is not going back"): one place back, to where the card was opened from
  describe('a double-click on the card in the middle: one place back', () => {
    const RFQ = node('rfq', 'RFQ-1', 'RFQ-1', { stage: 'rfq' })
    const INSIDE = reply([SAKURA, RFQ], 'BOM_PARTS', [ROTOR], { stage_index: 1 })
    const RFQ_ACROSS = { ...PUMP_ACROSS, node: RFQ, neighbours: [PUMP],
      edges: [{ id: 'q1', source: RFQ.id, target: PUMP.id, type: 'ASKS_FOR', label: 'Asks for' }],
      groups: [{ type: 'product', edge: 'ASKS_FOR', label: 'Products', shown: 1, total: 1 }] } as unknown as GraphNodeReply
    const wait = (ms = 700) => act(() => new Promise((done) => { window.setTimeout(done, ms) })) // (past the quiet time)
    const twice = (id: string) => act(() => { lastGraph().click(id); lastGraph().click(id) })
    const shows = (label: string) => waitFor(() => expect(acrossBox(label)).toBeInTheDocument())
    const chainOf = (...ids: string[]) => waitFor(() => {
      expect(cards(lastGraph())).toEqual(ids)
      expect(screen.queryByRole('region', { name: /^Connections of/ })).not.toBeInTheDocument()
    })
    const connect = () => fireEvent.click(screen.getAllByRole('button', { name: /^Show connections/ })[0])
    async function start(steps: GraphNode[], extra: Replies = {}) {
      fakeFetch(acrossReplies({ [lifecycleUrl([SAKURA])]: { body: SAKURA_CHAIN }, [lifecycleUrl([SAKURA, RFQ])]: { body: INSIDE },
        [nodeUrl(RFQ)]: { body: RFQ_ACROSS }, ...extra }))
      window.localStorage.setItem('mi.graphView', '3d')
      renderAt(guidedAddress(steps.map((step) => step.id)), <GraphPage />)
      await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(steps[steps.length - 1].id))
    }
    const openPump = async () => {
      await waitFor(() => expect(cards(lastGraph())).toContain(PUMP.id))
      fireEvent.doubleClick(within(acrossBox(RFQ.label)).getByRole('button', { name: PUMP.label }))
      await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id]))
      await waitFor(() => expect(lastGraph().ids()[0]).toBe(PUMP.id))
      await wait()
    }

    it('customer > RFQ > its connections > a product, and home again; the browser\'s Back and going in again', async () => {
      await start([SAKURA])
      twice(RFQ.id)
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id]))
      await chainOf(RFQ.id, ROTOR.id)
      connect()
      await shows(RFQ.label)
      await openPump()
      twice(PUMP.id)
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id]))
      await shows(RFQ.label)
      expect(screen.getByText(/Double-click the card in the middle to go back/)).toBeInTheDocument()
      await wait()
      twice(RFQ.id)
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
      await chainOf(SAKURA.id, RFQ.id)
      await wait()
      twice(SAKURA.id)                                                                    // the first card: it stays
      await wait()
      expect(stepsInAddress()).toEqual([SAKURA.id])
      await chainOf(SAKURA.id, RFQ.id)
      act(() => window.history.back())                                                    // the page left: as it was
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id]))
      await shows(RFQ.label)
      act(() => window.history.forward())
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
      await chainOf(SAKURA.id, RFQ.id)
      await wait()
      twice(RFQ.id)                                                                       // in again: its chain only
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id]))
      await chainOf(RFQ.id, ROTOR.id)
    })

    it('three levels: the pump\'s connections > customer > RFQ > its connections, each double-click one place', async () => {
      await start([PUMP])
      connect()
      const customers = await within(await waitFor(() => acrossBox())).findByRole('region', { name: 'Customers' })
      fireEvent.doubleClick(within(customers).getByRole('button', { name: SAKURA.label }))
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
      await chainOf(SAKURA.id, RFQ.id)
      await wait()
      twice(RFQ.id)
      await chainOf(RFQ.id, ROTOR.id)
      connect()
      await shows(RFQ.label)
      await openPump()
      twice(PUMP.id)
      await shows(RFQ.label)
      await wait()
      twice(RFQ.id)
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
      await chainOf(SAKURA.id, RFQ.id)
      await wait()
      twice(SAKURA.id)
      await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id]))
      await shows(PUMP.label)
    })

    it('fast or slow clicks never go two places; without connections the top card still goes one step back', async () => {
      await start([SAKURA, RFQ])
      const before = window.history.length
      connect()
      await shows(RFQ.label)
      act(() => lastGraph().click(RFQ.id))
      await wait()                                                                        // too slow: two single clicks
      act(() => lastGraph().click(RFQ.id))
      await wait()
      expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id])
      await shows(RFQ.label)
      act(() => { for (let i = 0; i < 4; i++) lastGraph().click(RFQ.id) })
      await wait()
      expect(stepsInAddress()).toEqual([SAKURA.id])
      expect(window.history.length).toBe(before + 1)
      await chainOf(SAKURA.id, RFQ.id)
      twice(RFQ.id)
      await chainOf(RFQ.id, ROTOR.id)
      await wait()
      twice(RFQ.id)
      await wait()
      expect(stepsInAddress()).toEqual([SAKURA.id])
      expect(window.history.length).toBe(before + 3)
    })

    it('a connection that is also in the chain\'s own row goes inside: back to the connections it was opened from', async () => {
      const inside = reply([SAKURA, RFQ, PUMP], 'BOM_PARTS', [ROTOR])
      await start([SAKURA, RFQ], { [lifecycleUrl([SAKURA, RFQ])]: { body: reply([SAKURA, RFQ], 'PRODUCTS', [PUMP]) }, [lifecycleUrl([SAKURA, RFQ, PUMP])]: { body: inside } })
      connect()
      await shows(RFQ.label)
      fireEvent.doubleClick(await within(acrossBox(RFQ.label)).findByRole('button', { name: PUMP.label }))
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id, PUMP.id]))
      await chainOf(PUMP.id, ROTOR.id)
      await wait()
      twice(PUMP.id)
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id]))
      await shows(RFQ.label)
      await wait()
      twice(RFQ.id)
      await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
      await chainOf(SAKURA.id, RFQ.id)
    })

    it('the connections of a card under the top one go back to the chain they were shown from', async () => {
      await start([SAKURA])
      act(() => lastGraph().click(RFQ.id))
      await wait()
      connect()
      await shows(RFQ.label)
      await openPump()
      twice(PUMP.id)
      await shows(RFQ.label)
      await wait()
      twice(RFQ.id)
      await chainOf(SAKURA.id, RFQ.id)
      await wait()
      expect(stepsInAddress()).toEqual([SAKURA.id])
    })
  })

  it('the browser\'s Back returns to the connections as well; closed by the user they stay closed', async () => {
    await fromConnections(SAKURA_CHAIN)
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(SAKURA.id))
    act(() => window.history.back())
    await connectionsBack()
    fireEvent.click(screen.getAllByRole('button', { name: 'Back to chain' })[0])
    await waitFor(() => expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    act(() => window.history.forward())
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
    act(() => window.history.back())
    await waitFor(() => expect(stepsInAddress()).toEqual([PUMP.id]))
    await waitFor(() => expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(screen.queryByRole('region', { name: `Connections of ${PUMP.label}` })).not.toBeInTheDocument()
  })

  it('a step deeper and back to the first card: Back still returns to the connections', async () => {
    const rfq = node('rfq', 'RFQ-1', 'RFQ-1', { stage: 'rfq' })
    await fromConnections(SAKURA_CHAIN)
    await waitFor(() => expect(lastGraph().ids()).toEqual([SAKURA.id, rfq.id]))
    fakeFetch(acrossReplies({ [lifecycleUrl([SAKURA, rfq])]: { body: reply([SAKURA, rfq], null, [], { reason: { title: 'No order for this RFQ', text: 'Lost.' } }) } }))
    act(() => lastGraph().props.onNodeClick(lastGraph().node(rfq.id), new MouseEvent('click')))
    await new Promise((done) => setTimeout(done, 600))
    fireEvent.click(within(panel()).getByRole('button', { name: 'Go inside ›' }))
    const card = await screen.findByRole('region', { name: 'Why the chain stops here' })
    fireEvent.click(within(card).getByRole('button', { name: '↩ Back one step' }))
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id]))
    await waitFor(() => expect(lastGraph().ids()[0]).toBe(SAKURA.id))
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    await connectionsBack()
  })

  it('an address opened directly that stops: Back goes to Browse; a step not read offers the way back too', async () => {
    fakeFetch(acrossReplies({ [lifecycleUrl([SAKURA])]: { body: STOPS }, [lifecycleUrl([OTHER])]: { status: 503, body: { detail: 'The data cannot be read right now.' } } }))
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    const card = await screen.findByRole('region', { name: 'Why the chain stops here' })
    expect(within(card).getAllByRole('button').map((button) => button.textContent)).toEqual(['↩ Back to Browse'])
    fireEvent.click(within(card).getByRole('button', { name: '↩ Back to Browse' }))
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeInTheDocument()
    cleanup()
    renderAt(guidedAddress([OTHER.id]), <GraphPage />)
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    fireEvent.click(within(alert).getByRole('button', { name: '↩ Back to Browse' }))
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeInTheDocument()
  })

  it('28-Dec: the item whose connections are shown has a strong card, a chain has none; the cards read a sharper copy', async () => {
    await pumpIn3d()
    const cardOf = (id: string) => (drawnOf(lastGraph(), id).children as Sprite[]).find((one) => one.userData.kind === 'card')
    expect(cardOf(PUMP.id)?.userData.strong).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
    await waitFor(() => expect(cardOf(PUMP.id)?.userData.strong).toBe(true))
    const chip = drawnOf(lastGraph(), SAKURA.id).children[0] as Sprite
    expect(chip.userData.kind).toBe('chip')
    // three.js' own words must still be there to be replaced (another version: this fails, not the picture)
    const shader = { fragmentShader: ShaderLib.sprite.fragmentShader }
    chip.material.onBeforeCompile(shader as never, null as never)
    expect(shader.fragmentShader).toContain('texture2D( map, vMapUv, -1.0 )')
    expect(shader.fragmentShader).not.toContain('#include <map_fragment>')
  })

  it('the 3D picture stops (WebGL context lost): a short message with Try again and Back - Try again draws it anew', async () => {
    await pumpIn3d()
    const before = graphs.length
    act(() => { lastGraph().canvas.dispatchEvent(new Event('webglcontextlost')) })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The 3D picture stopped')
    expect(alert.textContent).not.toMatch(/demo|simulated|synthetic|sample|generated|real data/i)
    expect(within(alert).getByRole('button', { name: '↩ Back to Browse' })).toBeInTheDocument()
    expect(graphs[before - 1].destroyed).toBe(true)
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(graphs.length).toBe(before + 1))
    await waitFor(() => expect(lastGraph().ids()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    // leaving 3D lets the context go on purpose: no message then
    const left = lastGraph()
    fireEvent.click(screen.getByRole('button', { name: '2D view' }))
    act(() => { left.canvas.dispatchEvent(new Event('webglcontextlost')) })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('the drawing throws: the message in its place (never a blank page), Try again draws it, Back leaves', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await pumpIn3d()
    const broken = lastGraph()
    broken.graphData = () => { throw new Error('the drawing broke') }
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The picture could not be drawn')
    expect(screen.getByRole('navigation', { name: 'Path' })).toBeInTheDocument()       // the rest of the page stays
    expect(within(alert).getByRole('button', { name: '↩ Back to Browse' })).toBeInTheDocument()
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(lastGraph()).not.toBe(broken))
    await waitFor(() => expect(lastGraph().ids()).toContain(PUMP.id))
    expect(screen.queryByText('The picture could not be drawn')).not.toBeInTheDocument()
  })

  it('a read with no answer: after a minute the error box with Try again and Back, never an endless wait', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})))
      renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
      expect(screen.getByText('Reading the next stage…')).toBeInTheDocument()
      await act(async () => { vi.advanceTimersByTime(READ_LIMIT + 10) })
      const alert = screen.getByRole('alert')
      expect(alert).toHaveTextContent('This is taking too long - please try again.')
      expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
      expect(within(alert).getByRole('button', { name: '↩ Back to Browse' })).toBeInTheDocument()
      expect(screen.queryByText('Reading the next stage…')).not.toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })
})
