// 22-Dec: the connections of a card in the Knowledge graph (GraphConnections, GraphAcross, graphAcrossData): the bands, their
// layout in 3D (no two cards or headings overlap), 5 cards of a band and "+N more" (its list: GraphListPopup.test.tsx), the
// search past them, many products by category, a drawing that stops. Going from card to card and back: GraphWalk.test.tsx.
// 3d-force-graph and ECharts are fakes; the fetch answers from test/acrossReplies.ts.
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ACROSS_COPY, type AcrossCard as Connection, ACROSS_EDGE, acrossView, canDrillAcross, byCategory, findWords, isCategoryCard, listOf, rowWords, shownAcross } from './graphAcrossData'
import { Group, type Sprite, ShaderLib } from 'three'
import { ACROSS_HEAD, type AcrossCard, JUNCTION, MORE, acrossGroups, acrossLayout } from '../charts/Graph3D'
import { type AcrossGroup3D, ACROSS_JOIN, FIT_PAD, MORE_SIZE, ZOOM_ROOM, acrossPicture, chipSizes, moreId, wrapName } from '../charts/acrossLayout'
import type { GraphNode, GraphNodeReply } from '../types'
import { charts } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import {
  BUYERS, CATEGORIES, MANY_ACROSS, MOTORS, PUMPS, SAKURA_ACROSS, productsReply, SELLERS, STATES, foundReply,
  MILL, MOTOR, OTHER, PAGE, PUMP, PUMP_ACROSS, ROTOR, ROTOR_ACROSS, SAKURA, TROCHOID, acrossReplies, node, nodeUrl,
} from '../test/acrossReplies'
import GraphPage from './GraphPage'
import { READ_LIMIT } from './graphRead'
import { TYPE_NAMES, placeAddress } from './graphData'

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
  renderAt(placeAddress(PUMP.id), <GraphPage />)
  await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(PUMP.id))
  return fetch
}

/** The cards the 3D drawing holds (not the bands' junctions). */
const cards = (graph: FakeForceGraph) => graph.ids().filter((id: string) => !id.startsWith(JUNCTION) && !id.startsWith(MORE))
const tiles = (graph: FakeForceGraph) => graph.ids().filter((id: string) => id.startsWith(MORE))
/** The words of a card's (or tile's) picture. */
const textOf = (graph: FakeForceGraph, id: string) => (drawnOf(graph, id).children as Sprite[])
  .filter((sprite) => sprite.visible && sprite.userData.text).map((sprite) => sprite.userData.text).join('|')
/** The pictures of a card as the library would get them now (its group: visible, scale, opacity). */
const drawnOf = (graph: FakeForceGraph, id: string) => graph.props.nodeThreeObject(graph.node(id)) as Group
/** The captions in the scene (the layers' and the bands' headings). */
const words = (graph: FakeForceGraph) => graph.stage.children.filter((child: unknown) => child instanceof Group)
  .flatMap((group: Group) => group.children as Sprite[]).filter((sprite: Sprite) => sprite.userData.kind === 'caption')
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

  it('every kind of card has connections of its own, a list card none', () => {
    expect(canDrillAcross(PUMP)).toBe(true)
    expect(canDrillAcross(node('visit', 'SV-1', 'Visit'))).toBe(true)
    expect(canDrillAcross(PAGE)).toBe(true)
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

describe('the 5 biggest, "+N more" and the search (graphAcrossData)', () => {
  const all = acrossView(MANY_ACROSS, PUMP.id)
  const customers = all.groups[0]

  it('each band its first 5, "5 of N"; a band with 5 or fewer whole; the tile stands for all the rest', () => {
    const view = shownAcross(all)
    expect(view.groups.map((group) => [group.title, group.shown, group.total, group.more])).toEqual([
      ['Customers', 5, 27, 22], ['Sales people', 5, 7, 2], ['States / countries', 5, 5, 0], ['Categories', 1, 1, 0]])
    expect(view.nodes).toHaveLength(16)
  })

  it('a card has the amount of its link, or none - its own total stays apart', () => {
    expect(customers.cards[0].node).toMatchObject({ amount: 5900000, invoices: 2 })
    expect(customers.cards[0].own.amount).toBe(59000000)
    const page = acrossView(PUMP_ACROSS, PUMP.id).groups[2].cards[0]
    expect([page.node.amount, page.node.amount_text]).toEqual([null, ''])
  })

  it('a found card joins its band once, beside the first 5; one of a band of lists stays out of the drawing', () => {
    const card = acrossView(foundReply([BUYERS[26]]), PUMP.id).groups[0].cards[0]
    const found = [{ group: customers.key, card }]
    expect(shownAcross(all, found).groups[0]).toMatchObject({ shown: 6, total: 27, more: 21 })
    expect(shownAcross(all, [...found, ...found.map((one) => ({ ...one, card: customers.cards[0] }))]).groups[0].cards).toHaveLength(6)
    const lists = byCategory(acrossView(SAKURA_ACROSS, SAKURA.id), SAKURA_ACROSS, SAKURA.id)
    const pump = acrossView(productsReply(PUMPS, 210), SAKURA.id).groups[0].cards[0]
    expect(shownAcross(lists, [{ group: lists.groups[0].key, card: pump }]).groups[0].cards).toEqual(lists.groups[0].cards)
  })

  it('many products: category cards that add up to the band, no connections of their own; each one a list with its title', () => {
    const plain = acrossView(SAKURA_ACROSS, SAKURA.id)
    const lists = byCategory(plain, SAKURA_ACROSS, SAKURA.id)
    const band = lists.groups[0]
    expect([band.title, band.type, band.cards.length, band.within?.count]).toEqual(['Product categories', 'category', 3, 280])
    expect(band.amount).toBe(CATEGORIES.reduce((sum, one) => sum + one.amount, 0))
    for (const { node: one } of band.cards) {
      expect(isCategoryCard(one.id)).toBe(true)
      expect(one.id).not.toBe(`category:${one.key}`)
      expect(canDrillAcross(one)).toBe(false)
    }
    expect(lists.groups.slice(1)).toEqual(plain.groups.slice(1))                              // the other bands as they were
    expect(listOf(lists.groups, { base: band.key, key: 'Trochoid pumps' }, SAKURA)).toMatchObject({ band: 'product', key: 'Trochoid pumps', title: 'Trochoid pumps of Sakura Pumps', count: 210 })
    expect(listOf(lists.groups, { base: band.key, key: 'No such' }, SAKURA)).toBeNull()
    expect(listOf(lists.groups, { base: band.key, key: '' }, SAKURA)).toBeNull()               // (lists: never all of them in one)
    expect(listOf(all.groups, { base: customers.key, key: '' }, PUMP)).toMatchObject({ band: 'customer', key: '', title: `Customers of ${PUMP.label}`, count: 27 })
  })

  it('a row of the list: its short facts, its amount at the right - only what the reply has', () => {
    const fact = (label: string, value: string) => ({ label, value, source: 'simulated' as const })
    const row = (card: GraphNode, edge?: Connection['edge']) => rowWords({ node: card, own: card, edge } as Connection)
    expect(row(node('rfq', 'R1', 'RFQ-1', { amount: 1250000, sub: 'Won · 2 lines', facts: [fact('Status', 'Won'), fact('Enquiry', '04-May-2026'), fact('Lines', '1')] })))
      .toEqual({ line: 'Won · enquiry 04-May-2026 · 1 line', side: 'INR 12.5 L' })
    expect(row(node('plan', 'P1', 'PO-1', { facts: [fact('Planned quantity', '40'), fact('Made (good)', '38'), fact('Status', 'Completed'), fact('Actual finish', '02-Jun-2026')] })))
      .toEqual({ line: 'planned 40 · made 38 · finished 02-Jun-2026', side: 'Completed' })
    expect(row(node('shipment', 'S1', 'SHP-1', { sub: 'INV-1 · 01-Feb-2026 · Delivered' }))).toEqual({ line: 'INV-1 · 01-Feb-2026 · Delivered', side: '' })
    expect(row(node('customer', '1', 'New', {}))).toEqual({ line: '', side: '' })
  })

  it('the words of the empty search box fit the bands', () => {
    expect(findWords(all.groups)).toBe('Find a customer, sales person…')
    expect(findWords(acrossView({ ...ROTOR_ACROSS, neighbours: [MILL] }, ROTOR.id).groups)).toBe('Find a supplier…')
  })

  it('the layout keeps a place for the tile, after the last card and clear of every card', () => {
    const ids = ['a', 'b', 'c', 'd', 'e']
    const sizes = new Map([...ids, `${MORE}k`].map((id) => [id, { w: 100, up: 16, down: 60 }]))
    const plan = acrossLayout([{ key: 'k', title: 'Customers', ids, total: 27, more: 22 }], sizes, { side: 90, up: 34, down: 84 },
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
    customer: (n) => [band('Products in Trochoid pumps', n, 210), band('Sales people', 1, 1), band('States / countries', 1, 1), band('Sale types', 2, 2)],
    product: (n) => [band('Customers', n, 440), band('Sales people', 5, 29), band('States / countries', 5, 20), band('Categories', 1, 1), band('Document pages', 2, 2)],
    category: (n) => [band('Products', n, 552), band('Customers', n, 2544), band('Sales people', n, 30), band('Document pages', 4, 4)],
    'sales person, state, sale type': (n) => [band('Customers', n, 3198), band('Product categories', 5, 5)],
    'sales person, state, sale type, a category open': (n) => [band('Customers', n, 3198), band('Products in Hydraulic motors', n, 542)],
    'sales person with few products': (n) => [band('Customers', n, 207), band('Products', n, 25)],
    supplier: (n) => [band('Supplies purchased parts and consumables', n, 339)],
    item: (n) => [band('Parts it contains', 5, 8), band('Used in products and assemblies', n, 60), band('Supplier and subcontractor', 2, 2)],
  }
  function band(title: string, n: number, total: number): AcrossGroup3D {
    const rest = total - n
    return { key: title, title, total, ids: Array.from({ length: n }, (_, i) => `${title}-${i}`),
      more: rest }
  }
  it('a card with 11 groups: the card in the middle stays near the top of the tall drawing', () => {
    const groups = Array.from({ length: 11 }, (_, i) => band(`Group ${i}`, 5, 20))
    const { plan } = acrossPicture(groups, ANCHOR, { width: 912, height: 580 }, (caption) => caption.length * 6.5)
    expect(plan.box.top).toBeLessThanOrEqual(340)
    expect(-plan.box.bottom).toBeGreaterThan(340)
  })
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
    expect(plan.spots.size).toBe(groups.reduce((sum, one) => sum + one.ids.length + (one.more ? 1 : 0), 0))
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

describe('the bands and the search on the page', () => {
  const findUrl = (q: string) => `${nodeUrl(PUMP)}&q=${q}`
  const many = (extra: Replies = {}) => acrossReplies({ [nodeUrl(PUMP)]: { body: MANY_ACROSS }, ...extra })
  const headings = (graph: FakeForceGraph) => words(graph).filter((sprite: Sprite) => sprite.userData.head).map((sprite: Sprite) => sprite.userData.text)
  const band = (title: string) => within(acrossBox()).getByRole('region', { name: title })
  const customerTile = `${MORE}BOUGHT|customer`
  const ids = (list: GraphNode[]) => list.map((one) => one.id)
  const buyersIn = (graph: FakeForceGraph) => cards(graph).filter((id: string) => id.startsWith('customer:'))

  async function open(replies = many()) {
    const fetch = await pumpIn3d(replies)
    await waitFor(() => expect(cards(lastGraph())).toContain(BUYERS[0].id))
    return { fetch, graph: lastGraph() }
  }

  it('the cards show the amount of their link, 5 of each band in the order asked for, the count in the hint', async () => {
    const { graph } = await open()
    expect(cards(graph).slice(1)).toEqual([...ids(BUYERS.slice(0, 5)), ...ids(SELLERS.slice(0, 5)), ...ids(STATES), TROCHOID.id])
    expect(headings(graph)).toEqual(['Customers · 5 of 27', 'Sales people · 5 of 7', 'States / countries · 5', 'Categories · 1'])
    expect(textOf(graph, BUYERS[0].id)).toContain('INR 59 L')                              // its link, not its own 5.9 Cr
    expect(textOf(graph, BUYERS[0].id)).not.toContain('Cr')
    expect(graph.props.nodeLabel(graph.node(BUYERS[0].id))).not.toContain('590,00,000')
    expect(screen.getByText(/^16 of 40 connections · click a card for its details, double-click it to see its connections$/)).toBeInTheDocument()
    expect(tiles(graph).map((id: string) => textOf(graph, id))).toEqual(['+22 more', '+2 more'])
    // the card's details: the link's amount, and its own total under its own name
    act(() => graph.click(BUYERS[0].id))
    const details = await within(panel()).findByRole('region', { name: 'Card details' })
    expect(details).toHaveTextContent('Net sales of this linklink Buyer 01')
    expect(details).toHaveTextContent('Total net sales590,00,000.00')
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
    expect(textOf(graph, customerTile)).toBe('+21 more')
    fireEvent.click(within(acrossBox()).getByRole('button', { name: BUYERS[26].label }))   // again: not twice
    expect(buyersIn(graph)).toHaveLength(6)

    fireEvent.change(box, { target: { value: '' } })
    expect(band('Customers')).toHaveTextContent('6 of 27')
    expect(band('Sales people')).toBeInTheDocument()
    fireEvent.change(box, { target: { value: 'buyer 26' } })
    fireEvent.click(await within(acrossBox()).findByRole('button', { name: BUYERS[25].label }))
    await waitFor(() => expect(buyersIn(graph)).toEqual(ids([...BUYERS.slice(0, 5), BUYERS[26], BUYERS[25]])))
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

    cleanup()
    renderAt(placeAddress(ROTOR.id), <GraphPage />)
    await within(await waitFor(() => acrossBox(ROTOR.label))).findByRole('region', { name: 'Used in' })
    expect(within(acrossBox(ROTOR.label)).queryByRole('searchbox')).toBeNull()
  })

  it('a card in two groups: drawn in both (the second as a copy), its link\'s own numbers in each', async () => {
    await pumpIn3d(acrossReplies({ [nodeUrl(PUMP)]: { body: { ...PUMP_ACROSS, neighbours: [ROTOR, MILL],
      edges: [{ id: 'a', source: PUMP.id, target: ROTOR.id, type: 'PARTS' }, { id: 'b', source: PUMP.id, target: ROTOR.id, type: 'SUSPECTED_ITEM' },
        { id: 'c', source: PUMP.id, target: MILL.id, type: 'PART_SUPPLIERS' }],
      groups: [{ edge: 'PARTS', band: 'PARTS', title: 'Parts', type: 'item', shown: 1, total: 1 },
        { edge: 'SUSPECTED_ITEM', band: 'SUSPECTED_ITEM', title: 'Suspected', type: 'item', shown: 1, total: 1 },
        { edge: 'PART_SUPPLIERS', band: 'PART_SUPPLIERS', title: 'Suppliers', type: 'supplier', shown: 1, total: 1 }] } as GraphNodeReply } }))
    const graph = lastGraph()
    expect(headings(graph)).toEqual(['Parts · 1', 'Suspected · 1', 'Suppliers · 1'])
    expect(cards(graph)).toHaveLength(4)
    const copy = cards(graph).find((id: string) => id.includes(ACROSS_COPY))!
    expect(textOf(graph, copy)).toContain(ROTOR.label)
    act(() => graph.click(copy))                                                             // the copy is the same card
    await waitFor(() => expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent(ROTOR.label))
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

    it(`${seller.type}: category cards; one opens as a list, the drawing stays`, async () => {
      fakeFetch(acrossReplies({
        [nodeUrl(seller)]: { body: across },
        [`${nodeUrl(seller)}&band=product&category=Trochoid+pumps`]: { body: sells(PUMPS, 210) },
      }))
      window.localStorage.setItem('mi.graphView', '3d')
      renderAt(placeAddress(seller.id), <GraphPage />)
      await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(seller.id))
      const card = 'within|BOUGHT|product|Trochoid pumps'
      await waitFor(() => expect(cards(lastGraph())).toContain(card))
      const graph = lastGraph()
      const heads = () => words(graph).filter((sprite: Sprite) => sprite.userData.head).map((sprite: Sprite) => sprite.userData.text)
      const box = acrossBox(seller.label)
      expect(heads()).toEqual([expect.stringMatching(/^Customers.* · 5 of 207$/), 'Product categories · 3'])
      expect(textOf(graph, card)).toBe('Trochoid pumps\n210 products · INR 8 Cr')
      expect(box).toHaveTextContent('280 products in 3 categories')
      const facts = screen.getByRole('region', { name: 'Middle card details' })                 // the panel: the same counts
      expect(facts).toHaveTextContent('Customers207')
      expect(facts).toHaveTextContent('Products280')
      const before = cards(graph)
      act(() => graph.click(card))
      const popup = await screen.findByRole('dialog', { name: `Trochoid pumps of ${seller.label}` })
      expect(await within(popup).findAllByRole('listitem')).toHaveLength(25)
      expect(popup).toHaveTextContent('210 in all')
      expect([cards(graph), heads()[1], graphs.length]).toEqual([before, 'Product categories · 3', 1])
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
    [nodeUrl(SAKURA)]: { body: SAKURA_ACROSS },
    [inUrl('Trochoid pumps')]: { body: productsReply(PUMPS, 210) }, [inUrl('Hydraulic motors')]: { body: productsReply(MOTORS, 60) },
    ...extra,
  })
  const box = () => acrossBox(SAKURA.label)
  const headings = (graph: FakeForceGraph) => words(graph).filter((sprite: Sprite) => sprite.userData.head).map((sprite: Sprite) => sprite.userData.text)

  async function open(extra: Replies = {}) {
    const fetch = fakeFetch(replies(extra))
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(placeAddress(SAKURA.id), <GraphPage />)
    await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(SAKURA.id))
    await waitFor(() => expect(cards(lastGraph())).toContain(card('Trochoid pumps')))
    return { fetch, graph: lastGraph() }
  }

  it('category cards, a click (a double-click: the same) opens one as a list in a popup: the drawing and the address stay', async () => {
    const { fetch, graph } = await open()
    expect(headings(graph)[0]).toBe('Product categories · 3')
    expect(textOf(graph, card('Trochoid pumps'))).toBe('Trochoid pumps\n210 products · INR 8 Cr')
    expect(cards(graph).some((id: string) => id.startsWith('product:'))).toBe(false)
    expect(box()).toHaveTextContent('280 products in 3 categories')
    expect(within(box()).getByRole('searchbox')).toHaveAttribute('placeholder', 'Find a product, sales person…')
    const before = [cards(graph), tiles(graph), headings(graph)]
    const places = window.history.length
    act(() => { graph.click(card('Trochoid pumps')); graph.click(card('Trochoid pumps')) })
    const popup = await screen.findByRole('dialog', { name: 'Trochoid pumps of Sakura Pumps' })
    expect(await within(popup).findByRole('button', { name: /^Pump 01/ })).toBeInTheDocument()
    expect(window.history.length).toBe(places + 1)                                           // one place, not two
    expect(stepsInAddress()).toEqual([SAKURA.id])
    expect(asked(fetch, inUrl('Trochoid pumps'))).toBe(1)
    expect([cards(graph), tiles(graph), headings(graph)]).toEqual(before)
    expect(graphs).toHaveLength(1)
  })

  it('the search: a product of a category shows its details, the drawing stays; a category found opens its list', async () => {
    const late = node('product', '999', 'Rare pump', { category: 'Trochoid pumps' })
    const { graph } = await open({ [findUrl('rare')]: { body: productsReply([late], 1) }, [findUrl('motor')]: { body: productsReply([], 0) } })
    const before = cards(graph)
    const search = within(box()).getByRole('searchbox')
    fireEvent.change(search, { target: { value: 'rare' } })
    fireEvent.click(await within(box()).findByRole('button', { name: 'Rare pump' }))
    await waitFor(() => expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent('Rare pump'))
    expect(cards(graph)).toEqual(before)
    fireEvent.change(search, { target: { value: 'motor' } })
    fireEvent.click(await within(box()).findByRole('button', { name: 'Hydraulic motors' }))
    expect(await screen.findByRole('dialog', { name: 'Hydraulic motors of Sakura Pumps' })).toBeInTheDocument()
  })
})

describe('a drawing that stops', () => {
  it('28-Dec: the item whose connections are shown has a strong card; the cards read a sharper copy', async () => {
    await pumpIn3d()
    const cardOf = (id: string) => (drawnOf(lastGraph(), id).children as Sprite[]).find((one) => one.userData.kind === 'card')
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
    await waitFor(() => expect(lastGraph().ids()).toContain(SAKURA.id))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    // leaving 3D lets the context go on purpose: no message then
    const left = lastGraph()
    fireEvent.click(screen.getByRole('button', { name: '2D view' }))
    act(() => { left.canvas.dispatchEvent(new Event('webglcontextlost')) })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('the drawing throws: the message in its place (never a blank page), Try again draws it, Back leaves', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await pumpIn3d(acrossReplies({ [nodeUrl(PUMP)]: { body: MANY_ACROSS }, [`${nodeUrl(PUMP)}&q=27`]: { body: foundReply([BUYERS[26]]) } }))
    const broken = lastGraph()
    broken.graphData = () => { throw new Error('the drawing broke') }
    fireEvent.change(within(acrossBox()).getByRole('searchbox'), { target: { value: '27' } }) // a card more in the drawing
    fireEvent.click(await within(acrossBox()).findByRole('button', { name: BUYERS[26].label }))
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
      renderAt(placeAddress(SAKURA.id), <GraphPage />)
      expect(screen.getByText('Reading the connections…')).toBeInTheDocument()
      await act(async () => { vi.advanceTimersByTime(READ_LIMIT + 10) })
      const alert = screen.getByRole('alert')
      expect(alert).toHaveTextContent('This is taking too long - please try again.')
      expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
      expect(within(alert).getByRole('button', { name: '↩ Back to Browse' })).toBeInTheDocument()
      expect(screen.queryByText('Reading the connections…')).not.toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })
})
