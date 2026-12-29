// 22-Dec: the connections of a card in the Knowledge graph (GraphConnections, GraphAcross, graphAcrossData). 28-Dec (owner: "too
// many, not able to see"): one card for each group, a group of one record as that record; where they stand (acrossLayout: no
// two overlap, no line over a card), the panel's list and its search, a drawing that stops. The popup of a list:
// GraphListPopup.test.tsx; going from card to card and back: GraphWalk.test.tsx, GraphInside.test.tsx. 3d-force-graph and
// ECharts are fakes; the fetch answers from test/acrossReplies.ts.
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ACROSS_COPY, type AcrossCard, ACROSS_EDGE, acrossView, canDrillAcross, drawnIds, findWords, groupCard, isListCard, listOf, listOfId, rowWords, withFoundLists } from './graphAcrossData'
import { type Group, Scene, type Sprite, ShaderLib } from 'three'
import { FIT_PAD, ZOOM_IN, acrossPlan, wrapName } from '../charts/acrossLayout'
import { readColours } from '../charts/chartOption'
import ConnectionLines, { type Line3D } from '../charts/connectionLines3d'
import ConnectionLines2D from '../charts/connectionLines2d'
import { FAINT, GROW_MS, STRONG } from '../charts/connectionLook'
import type { GraphNode, GraphNodeReply } from '../types'
import { charts } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { type FakeForceGraph, graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import {
  BUYERS, CATEGORIES, MANY_ACROSS, PUMPS, SAKURA_ACROSS, SELLERS, STATES, foundReply, productsReply,
  MILL, MOTOR, OTHER, PAGE, PUMP, PUMP_ACROSS, PUMP_SINGLES, ROTOR, ROTOR_ACROSS, SAKURA, TROCHOID, acrossReplies, node, nodeUrl,
} from '../test/acrossReplies'
import GraphPage from './GraphPage'
import { READ_LIMIT } from './graphRead'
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

/** The cards the 3D drawing holds. */
const cards = (graph: FakeForceGraph) => graph.ids()
/** The words of a card's picture. */
const textOf = (graph: FakeForceGraph, id: string) => (drawnOf(graph, id).children as Sprite[])
  .filter((sprite) => sprite.visible && sprite.userData.text).map((sprite) => sprite.userData.text).join('|')
/** The pictures of a card as the library would get them now (its group: visible, scale, opacity). */
const drawnOf = (graph: FakeForceGraph, id: string) => graph.props.nodeThreeObject(graph.node(id)) as Group
/** Does this line pass through the box? */
const crosses = ({ x1, y1, x2, y2 }: { x1: number; y1: number; x2: number; y2: number }, box: { left: number; right: number; top: number; bottom: number }) =>
  Array.from({ length: 21 }, (_, i) => [x1 + ((x2 - x1) * i) / 20, y1 + ((y2 - y1) * i) / 20])
    .some(([x, y]) => x > box.left - 5 && x < box.right + 5 && y > box.top - 5 && y < box.bottom + 5)
/** Do two boxes (x from left to right, y from bottom to top) overlap? */
const overlap = (a: number[], b: number[]) => a[0] < b[1] && b[0] < a[1] && a[2] < b[3] && b[2] < a[3]
/** The rows of the panel's list. */
const rows = (label = PUMP.label) => within(acrossBox(label)).getAllByRole('listitem').map((row) => row.textContent)
const CUSTOMERS = 'within|BOUGHT|customer|'
const PRODUCTS = 'within|BOUGHT|product|'

describe('one card for each group (graphAcrossData)', () => {
  const made = (reply: GraphNodeReply, anchor = reply.node.id) => acrossView(reply, anchor).map((group) => groupCard(group, anchor))
  const said = (reply: GraphNodeReply) => made(reply).map(({ node: { id, label, line } }) => [id, label, line])

  it('a group of many: its name and how many, in all; a group of one record: that record, with the group\'s name', () => {
    expect(said(PUMP_ACROSS)).toEqual([[CUSTOMERS, 'Customers', '14'], [TROCHOID.id, TROCHOID.label, 'Category'], [PAGE.id, PAGE.label, 'Document']])
    expect(said(MANY_ACROSS)).toEqual([[CUSTOMERS, 'Customers', '27'], ['within|HANDLED_BY|sales_person|', 'Sales people', '7'],
      ['within|IN_STATE|state|', 'States / countries', '5'], [TROCHOID.id, TROCHOID.label, 'Category']])
    for (const { drawn } of made(MANY_ACROSS)) expect(drawn.id.startsWith(ACROSS_EDGE)).toBe(true)
  })

  it('many products: still one card, with the amount of all of them (its lists cover them); the lists are no cards', () => {
    expect(said(SAKURA_ACROSS)).toEqual([[PRODUCTS, 'Products', '280 · INR 10.1 Cr'], ['sales_person:5', 'Rekha', 'Sales person']])
  })

  it('an amount only when it is that of the whole group, and not of who sold it', () => {
    const all = (total: number) => ({ ...PUMP_ACROSS, neighbours: [SAKURA, OTHER], groups: [{ ...PUMP_ACROSS.groups[0], total }] })
    expect(said(all(2))[0][2]).toBe('2 · INR 6 L')
    expect(said(all(14))[0][2]).toBe('14')
    const sellers = { ...MANY_ACROSS, neighbours: SELLERS, groups: [MANY_ACROSS.groups[1]] }
    expect(acrossView(sellers, PUMP.id)[0].amount).toBeGreaterThan(0)
    expect(said(sellers)[0][2]).toBe('7')
  })

  it('a BOM card: its groups by name; the middle drawn as a copy keeps the links on the drawn id; the kind of its cards', () => {
    const anchor = `${ROTOR.id}#again`
    expect(made(ROTOR_ACROSS, anchor).map(({ node: one, drawn }) => [one.label, one.line, drawn.source])).toEqual([
      ['Used in', '2', anchor], ['Precision Mills', 'Supplied by', anchor]])
    const bar = (key: string) => node('item', key, key, { item_type: 'Raw stock' })
    const parts = made({ ...ROTOR_ACROSS, neighbours: [bar('A'), bar('B')], edges: [], groups: [{ edge: 'other', type: 'item', shown: 2, total: 2 }] } as GraphNodeReply)
    expect(parts[0].node).toMatchObject({ type: 'item', item_type: 'Raw stock' })
  })

  it('every kind of card has connections of its own, a list card none; a record in two groups is drawn as a copy', () => {
    for (const card of [PUMP, node('visit', 'SV-1', 'Visit'), PAGE]) expect(canDrillAcross(card)).toBe(true)
    const [list, one] = made(PUMP_ACROSS)
    expect([isListCard(list.node.id), canDrillAcross(list.node)]).toEqual([true, false])
    expect(listOfId(list.node.id)).toEqual({ base: 'BOUGHT|customer', key: '' })
    expect(listOfId('within|RFQS||won')).toEqual({ base: 'RFQS|', key: 'won' })
    expect(drawnIds([one, list, one])).toEqual([TROCHOID.id, CUSTOMERS, `${TROCHOID.id}${ACROSS_COPY}1`])
  })

  it('a card has the amount of its link, or none - its own total stays apart', () => {
    const [customers] = acrossView(MANY_ACROSS, PUMP.id)
    expect(customers.cards[0].node).toMatchObject({ amount: 5900000, invoices: 2 })
    expect(customers.cards[0].own.amount).toBe(59000000)
    const page = acrossView(PUMP_ACROSS, PUMP.id)[2].cards[0]
    expect([page.node.amount, page.node.amount_text]).toEqual([null, ''])
  })

  it('the popup of a group: all of it, its lists as filters; the search finds a list by its name', () => {
    const groups = acrossView(SAKURA_ACROSS, SAKURA.id)
    expect(listOf(groups, 'BOUGHT|product', SAKURA)).toMatchObject({ band: 'product', title: 'Products of Sakura Pumps', count: 280, products: true,
      filters: CATEGORIES.map(({ key, label, products }) => ({ key, label, count: products })) })
    expect(listOf(groups, 'HANDLED_BY|sales_person', SAKURA, 'Pune')).toMatchObject({ title: 'Sales people of Sakura Pumps for Pune', filters: [], products: false })
    expect(listOf(groups, 'NO|', SAKURA)).toBeNull()
    const [found] = withFoundLists([], groups, SAKURA.id, 'MOTOR')
    expect([found.title, found.cards.map((card) => [card.node.id, card.node.line])]).toEqual(['Product categories', [[`${PRODUCTS}Hydraulic motors`, '60 · INR 2 Cr']]])
  })

  it('a row of the list: its short facts, its amount at the right - only what the reply has', () => {
    const fact = (label: string, value: string) => ({ label, value, source: 'simulated' as const })
    const row = (card: GraphNode, edge?: AcrossCard['edge']) => rowWords({ node: card, own: card, edge } as AcrossCard)
    expect(row(node('rfq', 'R1', 'RFQ-1', { amount: 1250000, sub: 'Won · 2 lines', facts: [fact('Status', 'Won'), fact('Enquiry', '04-May-2026'), fact('Lines', '1')] })))
      .toEqual({ line: 'Won · enquiry 04-May-2026 · 1 line', side: 'INR 12.5 L' })
    expect(row(node('plan', 'P1', 'PO-1', { facts: [fact('Planned quantity', '40'), fact('Made (good)', '38'), fact('Status', 'Completed'), fact('Actual finish', '02-Jun-2026')] })))
      .toEqual({ line: 'planned 40 · made 38 · finished 02-Jun-2026', side: 'Completed' })
    expect(row(node('shipment', 'S1', 'SHP-1', { sub: 'INV-1 · 01-Feb-2026 · Delivered' }))).toEqual({ line: 'INV-1 · 01-Feb-2026 · Delivered', side: '' })
    expect(row(node('customer', '1', 'New', {}))).toEqual({ line: '', side: '' })
  })

  it('the words of the empty search box fit the groups', () => {
    expect(findWords(acrossView(MANY_ACROSS, PUMP.id))).toBe('Find a customer, sales person…')
    expect(findWords(acrossView({ ...ROTOR_ACROSS, neighbours: [MILL] }, ROTOR.id))).toBe('Find a supplier…')
  })
})

type At = { x: number; y: number }
/** Do the pieces a-b and c-d cross? */
const meet = (a: At, b: At, c: At, d: At) => {
  const turn = (p: At, q: At, r: At) => (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x)
  return turn(a, b, c) * turn(a, b, d) < 0 && turn(c, d, a) * turn(c, d, b) < 0
}

describe('the lines to the cards (connectionLines3d, connectionLines2d)', () => {
  const three: Line3D[] = ['a', 'b'].map((id, i) => ({ id, colour: '#16A34A', card: 200, delay: 0,
    points: [0, 50, 100].map((x) => ({ x, y: x * i, z: 0 })) }))
  const how = (motion: boolean) => ({ fresh: true, motion, unit: 0.3, colours: readColours() })

  it('3D: they grow once, then stand still; the marked one stronger, the others lighter, and back; another theme repaints them', () => {
    const lines = new ConnectionLines(new Scene())
    lines.set(three, how(true))
    const { a, b } = Object.fromEntries(lines.drawn)
    const began = a.begin
    const shares = [0, 100, 200, GROW_MS, GROW_MS + 500].map((ms) => { lines.frame(began + ms); return a.grown })
    expect([shares[0], shares[3], shares[4]]).toEqual([0, 1, 1])
    expect(shares[1]).toBeGreaterThan(0.5)                                                  // fast at first
    expect(shares[2]).toBeGreaterThan(shares[1])
    lines.set(three, { ...how(true), fresh: false })                                        // the same again: not drawn anew
    expect([lines.drawn.get('a'), a.grown]).toEqual([a, 1])
    lines.mark('a', true)
    for (let i = 1; i <= 20; i += 1) lines.frame(began + 1000 + i * 50)
    expect([a.wide, a.strength, b.wide, b.strength]).toEqual([STRONG, 1, 1, FAINT])
    lines.mark(null, true)
    for (let i = 1; i <= 20; i += 1) lines.frame(began + 3000 + i * 50)
    expect([a.wide, a.strength, b.wide, b.strength]).toEqual([1, 1, 1, 1])
    const { band } = a
    lines.recolour({ ...readColours(), dark: true })
    expect(a.band).toBe(band)
    lines.dispose()
    expect(lines.bands.children).toHaveLength(0)
  })

  it('3D, less motion: there at once, and marked at once', () => {
    const lines = new ConnectionLines(new Scene())
    lines.set(three, how(false))
    const { a, b } = Object.fromEntries(lines.drawn)
    expect([a.grown, a.band.material.uniforms.uGrown.value]).toEqual([1, 1])
    lines.mark('b', false)
    expect([b.wide, a.strength]).toEqual([STRONG, FAINT])
  })

  it('2D: under the cards on the chart\'s own canvas, following its zoom; the marked one stronger; they grow only when asked', () => {
    const added: unknown[] = []
    let zoom = 1
    const zr = { add: (one: unknown) => added.push(one), remove: vi.fn() }
    const chart = { getZr: () => zr, on: vi.fn(), off: vi.fn(), convertToPixel: (_: unknown, [x, y]: number[]) => [300 + x * zoom, 200 + y * zoom] }
    const lines = new ConnectionLines2D(chart as never)
    const flat = three.map(({ id, colour, points }) => ({ id, colour, points: points.map(({ x, y }): [number, number] => [x, y]) }))
    lines.set(flat, readColours(), false)
    const { a, b } = Object.fromEntries(lines.drawn)
    expect(added).toEqual([lines.group])
    expect([lines.group.x, lines.group.y, lines.group.scaleX, a.curve.z, a.curve.shape.grown, a.curve.style.lineWidth]).toEqual([300, 200, 1, 1, 1, 2])
    lines.mark('a', false)
    expect([a.curve.style.lineWidth, b.curve.style.opacity]).toEqual([2 * STRONG, FAINT])
    zoom = 0.5
    chart.on.mock.calls.find(([name]) => name === 'graphRoam')![1]()
    expect([lines.group.scaleX, b.curve.style.lineWidth * 0.5]).toEqual([0.5, 1.5])         // never too thin to see
    lines.set(flat, readColours(), true)
    expect(lines.drawn.get('a')!.curve.shape.grown).toBe(0)
    lines.dispose()
    expect(zr.remove).toHaveBeenCalledWith(lines.group)
  })
})

describe('where the cards stand (acrossLayout)', () => {
  const MIDDLE = { side: 107, up: 34, down: 84, ring: 43 }
  const PAGE_VIEW = { width: 837, height: 580 }          // 1366 x 768 with the details beside it
  const VIEWS = { 'the page': PAGE_VIEW, 'without details': { width: 1190, height: 580 }, 'full screen': { width: 1300, height: 640, screen: true }, 'a phone': { width: 358, height: 580 } }
  const idsOf = (n: number) => Array.from({ length: n }, (_, i) => `g${i}`)
  for (const [name, view] of Object.entries(VIEWS)) {
    it(`${name}: 1 to 15 cards - none covers another or the middle one, no line passes a card, all in the drawing`, () => {
      for (let n = 1; n <= 15; n += 1) {
        const plan = acrossPlan(idsOf(n), MIDDLE, view)
        const { w, h } = plan.chip
        const boxes = [...plan.spots].map(([id, { x, y }]) => ({ id, box: [x - w / 2, x + w / 2, y - h / 2, y + h / 2] }))
        expect(boxes).toHaveLength(n)
        boxes.forEach(({ id, box }, i) => {
          expect(overlap(box, [-MIDDLE.side, MIDDLE.side, -MIDDLE.down, MIDDLE.up])).toBe(false)
          boxes.slice(i + 1).forEach((other) => expect(overlap(box, other.box)).toBe(false))
          // its line: along no card, and not over the middle card's name
          const line = plan.lines.get(id)!
          const name = { left: -MIDDLE.side + 6, right: MIDDLE.side - 6, top: -MIDDLE.down, bottom: -MIDDLE.ring - 1 }
          line.slice(1).forEach((p, k) => {
            const piece = { x1: line[k].x, y1: line[k].y, x2: p.x, y2: p.y }
            for (const other of boxes) {
              const [left, right, top, bottom] = other.box
              expect(crosses(piece, { left: left + 8, right: right - 8, top: top + 8, bottom: bottom - 8 }), `${n}: ${id} over ${other.id}`).toBe(false)
            }
            if (view.width > 480) expect(p.y < name.bottom && p.y > name.top && Math.abs(p.x) < name.right, `${n}: ${id} over the name`).toBe(false)
          })
        })
        const back = Math.max(1, plan.scale)
        expect((plan.box.right - plan.box.left) / back).toBeLessThanOrEqual(view.width)
        expect((plan.box.top - plan.box.bottom) / back).toBeLessThanOrEqual(plan.height)
      }
    })
  }

  it('both sides hold as many cards (one more at the left), centred on the middle card, which is in the centre of the drawing', () => {
    for (const n of [1, 2, 7, 11, 12]) {
      const plan = acrossPlan(idsOf(n), MIDDLE, PAGE_VIEW)
      const spots = [...plan.spots.values()]
      const [left, right] = [spots.filter(({ x }) => x < 0), spots.filter(({ x }) => x > 0)]
      expect(Math.abs(left.length - right.length)).toBeLessThanOrEqual(1)
      for (const side of [left, right]) expect(side.reduce((sum, { y }) => sum + y, 0)).toBeCloseTo(0)
      expect([plan.box.left + plan.box.right, plan.box.top + plan.box.bottom]).toEqual([0, 0])
      expect(plan.height).toBeGreaterThanOrEqual(340)
      expect(plan.height).toBeLessThanOrEqual(n > 8 ? 580 : n > 2 ? 400 : 340)                            // no big empty space for few cards
    }
    expect(acrossPlan(idsOf(20), MIDDLE, PAGE_VIEW).height).toBeGreaterThan(580)
    expect(acrossPlan(idsOf(6), MIDDLE, { width: 1190, height: 580 }).chip.w).toBe(240)
    expect(acrossPlan(idsOf(6), MIDDLE, { ...PAGE_VIEW, need: 290 }).chip.w).toBe(290)                       // wider for long names and counts
    expect(ZOOM_IN * FIT_PAD).toBeGreaterThan(0)
  })

  it('a line leaves the left or right of the circle and meets the middle of its card\'s side, level at both ends; none crosses another', () => {
    for (const view of Object.values(VIEWS)) {
      for (const n of [2, 7, 11, 12]) {
        const plan = acrossPlan(idsOf(n), MIDDLE, view)
        for (const [id, line] of plan.lines) {
          const [spot, first, last] = [plan.spots.get(id)!, line[0], line[line.length - 1]]
          expect(Math.hypot(first.x, first.y)).toBeCloseTo(MIDDLE.ring)
          expect([Math.abs(first.y) < MIDDLE.ring / 2, Math.sign(first.x)]).toEqual([true, Math.sign(spot.x)])
          expect(Math.abs(Math.abs(last.x - spot.x) - plan.chip.w / 2)).toBeLessThanOrEqual(2)
          expect(last.y).toBeCloseTo(spot.y)
          const slope = (a: typeof first, b: typeof first) => Math.abs((b.y - a.y) / (b.x - a.x))
          // (a phone's turn into the first card, 3 px, is shorter than one piece of the line)
          expect(slope(line[line.length - 2], last)).toBeLessThan(view.width > 480 ? 0.12 : 0.45)
          expect(slope(first, line[1])).toBeLessThan(0.35)
        }
        const all = [...plan.lines.entries()]
        all.forEach(([id, a], i) => all.slice(i + 1).forEach(([other, b]) => {
          const cross = a.slice(1).some((p, k) => b.slice(1).some((q, m) => meet(a[k], p, b[m], q)))
          expect(cross, `${view.width} ${n}: ${id} and ${other}`).toBe(false)
        }))
      }
    }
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

describe('the cards and the search on the page', () => {
  const findUrl = (q: string) => `${nodeUrl(PUMP)}&q=${q}`
  const many = (extra: Replies = {}) => acrossReplies({ [nodeUrl(PUMP)]: { body: MANY_ACROSS }, ...extra })
  const DRAWN = [PUMP.id, CUSTOMERS, 'within|HANDLED_BY|sales_person|', 'within|IN_STATE|state|', TROCHOID.id]

  async function open(replies = many()) {
    const fetch = await pumpIn3d(replies)
    await waitFor(() => expect(cards(lastGraph())).toContain(CUSTOMERS))
    return { fetch, graph: lastGraph() }
  }

  it('one card for each group, in the drawing and the panel; a line to each; a record\'s card shows its details', async () => {
    const { graph } = await open()
    expect(cards(graph)).toEqual(DRAWN)
    expect(graph.data.links).toHaveLength(0)                                                 // the lines are the page's own
    const bands = (graph.stage.children as Group[]).find((one) => one.renderOrder === 15)!
    expect(bands.children).toHaveLength(4)
    const strengths = () => { (graph.stage as unknown as { onBeforeRender: () => void }).onBeforeRender()
      return bands.children.map((one) => (one as unknown as { material: { uniforms: { uStrength: { value: number } } } }).material.uniforms.uStrength.value) }
    act(() => graph.hover(CUSTOMERS))                                                        // (less motion in the tests: at once)
    expect(strengths()).toEqual([1, FAINT, FAINT, FAINT])
    act(() => graph.hover(null))
    expect(strengths()).toEqual([1, 1, 1, 1])
    fireEvent.focus(within(acrossBox()).getByRole('button', { name: 'Sales people' }))       // the keyboard on its row
    expect(strengths()).toEqual([FAINT, 1, FAINT, FAINT])
    fireEvent.blur(within(acrossBox()).getByRole('button', { name: 'Sales people' }))
    expect(textOf(graph, CUSTOMERS)).toBe('Customers\n27')
    expect(textOf(graph, TROCHOID.id)).toBe('Trochoid pumps\nCategory')
    // the mouse or the keyboard on it: its box is lifted; selected: its own border
    const look = (id: string) => (({ over, chosen }) => [over, chosen])((drawnOf(graph, id).children[0] as Sprite).userData)
    act(() => graph.hover(CUSTOMERS))
    expect([look(CUSTOMERS), look(TROCHOID.id)]).toEqual([[true, false], [false, false]])
    act(() => graph.hover(null))
    fireEvent.focus(within(acrossBox()).getByRole('button', { name: 'Sales people' }))
    expect([look(CUSTOMERS)[0], look('within|HANDLED_BY|sales_person|')[0]]).toEqual([false, true])
    fireEvent.blur(within(acrossBox()).getByRole('button', { name: 'Sales people' }))
    expect(rows()).toEqual(['Customers27', 'Sales people7', 'States / countries5', 'Trochoid pumpsCategory'])
    expect(document.querySelector('[data-graph-hint]')).toHaveTextContent('Click a list to open it · click a single card for its details, double-click it to go inside')
    act(() => graph.click(TROCHOID.id))
    const details = await within(panel()).findByRole('region', { name: 'Card details' })
    expect(details).toHaveTextContent('Trochoid pumps')
    expect(details).toHaveTextContent('Total net sales6,20,00,000.00')
  })

  it('the RFQs\' amount is the quoted value, and says so', () => {
    const rfq = { type: 'rfq', key: 'RFQS|', title: 'RFQs', looks: ['rfq'], cards: [], total: 301, amount: 185000000 } as unknown as Parameters<typeof groupCard>[0]
    const { node: card } = groupCard(rfq, PUMP.id)
    expect([card.line, card.box]).toEqual(['301 · INR 18.5 Cr quoted', { count: '301', small: 'INR 18.5 Cr quoted' }])
    expect(groupCard({ ...rfq, type: 'product', title: 'Products' }, PUMP.id).node.line).toBe('301 · INR 18.5 Cr')
  })

  it('the search: a customer past the first 25 is found and shows its details, the drawing stays; cleared: the groups again', async () => {
    const { graph } = await open(many({ [findUrl('buyer+27')]: { body: foundReply([BUYERS[26]]) }, [findUrl('zzz')]: { body: foundReply([]) } }))
    const box = within(acrossBox()).getByRole('searchbox', { name: `Find a connection of ${PUMP.label} by name or code` })
    expect(box).toHaveAttribute('placeholder', 'Find a customer, sales person…')
    fireEvent.change(box, { target: { value: 'zzz' } })
    expect(await within(acrossBox()).findByText('No match for "zzz".')).toBeInTheDocument()
    fireEvent.change(box, { target: { value: 'buyer 27' } })
    const result = await within(acrossBox()).findByRole('button', { name: BUYERS[26].label })
    expect(within(acrossBox()).getAllByRole('region')).toHaveLength(1)                     // the results only
    expect(within(acrossBox()).getByRole('region', { name: 'Customers' })).toHaveTextContent('INR 33 L · 2 invoices')
    fireEvent.click(result)
    await waitFor(() => expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent(BUYERS[26].label))
    expect(cards(graph)).toEqual(DRAWN)
    fireEvent.change(box, { target: { value: '' } })
    expect(rows()).toHaveLength(4)
  })

  it('a late answer to an older text is ignored; no search box when no group has more than 5', async () => {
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
    await within(await waitFor(() => acrossBox(ROTOR.label))).findByRole('button', { name: 'Used in' })
    expect(within(acrossBox(ROTOR.label)).queryByRole('searchbox')).toBeNull()
  })

  it('a card in two groups: drawn in both (the second as a copy), with the name of each', async () => {
    await pumpIn3d(acrossReplies({ [nodeUrl(PUMP)]: { body: { ...PUMP_ACROSS, neighbours: [ROTOR, MILL],
      edges: [{ id: 'a', source: PUMP.id, target: ROTOR.id, type: 'PARTS' }, { id: 'b', source: PUMP.id, target: ROTOR.id, type: 'SUSPECTED_ITEM' },
        { id: 'c', source: PUMP.id, target: MILL.id, type: 'PART_SUPPLIERS' }],
      groups: [{ edge: 'PARTS', band: 'PARTS', title: 'Parts', type: 'item', shown: 1, total: 1 },
        { edge: 'SUSPECTED_ITEM', band: 'SUSPECTED_ITEM', title: 'Suspected', type: 'item', shown: 1, total: 1 },
        { edge: 'PART_SUPPLIERS', band: 'PART_SUPPLIERS', title: 'Suppliers', type: 'supplier', shown: 1, total: 1 }] } as GraphNodeReply } }))
    const graph = lastGraph()
    expect(rows()).toEqual([`${ROTOR.label}Part`, `${ROTOR.label}Suspected`, 'Precision MillsSupplier'])
    expect(cards(graph)).toHaveLength(4)
    const copy = cards(graph).find((id: string) => id.includes(ACROSS_COPY))!
    expect(textOf(graph, copy)).toContain(ROTOR.label)
    act(() => graph.click(copy))                                                             // the copy is the same card
    await waitFor(() => expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent(ROTOR.label))
  })
})

describe('a list opens in its popup, from every kind of card', () => {
  const SELLING = [[SELLERS[0], 'HANDLED_BY'], [STATES[0], 'IN_STATE'], [node('sale_type', 'Domestic', 'Domestic'), 'BUYS_AS']] as const
  it.each(SELLING)('case %#: customers and products, a card each; the products open with their categories as filters', async (seller, edgeType) => {
    const sells = (list: GraphNode[], total: number): GraphNodeReply => ({ ...productsReply(list, total), node: seller,
      edges: productsReply(list, total).edges.map((one) => ({ ...one, id: `${seller.id}|${one.target}`, source: seller.id })) })
    const products = sells(PUMPS, 280)
    const across: GraphNodeReply = { ...products, neighbours: [...BUYERS.slice(0, 25), ...PUMPS],
      edges: [...BUYERS.slice(0, 25).map((one) => ({ id: `${one.id}|${seller.id}`, source: one.id, target: seller.id, type: edgeType, amount: 1000 })), ...products.edges],
      groups: [{ edge: edgeType, type: 'customer', shown: 25, total: 207 }, { edge: 'BOUGHT', type: 'product', shown: 25, total: 280, categories: CATEGORIES }] }
    fakeFetch(acrossReplies({ [nodeUrl(seller)]: { body: across }, [`${nodeUrl(seller)}&band=product`]: { body: products } }))
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(placeAddress(seller.id), <GraphPage />)
    await waitFor(() => expect(lastGraph() && cards(lastGraph())).toEqual([seller.id, `within|${edgeType}|customer|`, PRODUCTS]))
    const graph = lastGraph()
    expect(rows(seller.label)[1]).toBe('Products280 · INR 10.1 Cr')
    act(() => graph.click(PRODUCTS))
    const popup = await screen.findByRole('dialog', { name: `Products of ${seller.label}` })
    expect(await within(popup).findAllByRole('listitem')).toHaveLength(5)
    expect(within(within(popup).getByRole('group', { name: 'Show only' })).getAllByRole('button').map((one) => one.textContent))
      .toEqual(['All 280', 'Trochoid pumps 210', 'Hydraulic motors 60', 'GCI 10'])
    expect([cards(graph).length, graphs.length]).toEqual([3, 1])
  })

  it('a double-click on a list card: the same, one place in the history; a category found by the search: the popup with that filter', async () => {
    const [all, motors] = [`${nodeUrl(SAKURA)}&band=product`, `${nodeUrl(SAKURA)}&band=product&category=Hydraulic+motors`]
    const fetch = fakeFetch(acrossReplies({ [all]: { body: productsReply(PUMPS, 280) }, [motors]: { body: productsReply([MOTOR], 60) },
      [`${nodeUrl(SAKURA)}&q=motor`]: { body: productsReply([], 0) } }))
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(placeAddress(SAKURA.id), <GraphPage />)
    await waitFor(() => expect(lastGraph() && cards(lastGraph())).toEqual([SAKURA.id, PRODUCTS, 'sales_person:5']))
    const places = window.history.length
    act(() => { lastGraph().click(PRODUCTS); lastGraph().click(PRODUCTS) })
    const popup = await screen.findByRole('dialog', { name: 'Products of Sakura Pumps' })
    await within(popup).findByRole('button', { name: /^Pump 01/ })
    expect(window.history.length).toBe(places + 1)
    expect(asked(fetch, all)).toBe(1)
    expect(stepsInAddress()).toEqual([SAKURA.id])
    fireEvent.click(within(popup).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.change(within(acrossBox(SAKURA.label)).getByRole('searchbox'), { target: { value: 'motor' } })
    fireEvent.click(await within(acrossBox(SAKURA.label)).findByRole('button', { name: 'Hydraulic motors' }))
    const again = await screen.findByRole('dialog', { name: 'Products of Sakura Pumps' })
    expect(within(again).getByRole('button', { name: /^Hydraulic motors/ })).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() => expect(within(again).getAllByRole('listitem')).toHaveLength(1))
  })
})

describe('a drawing that stops', () => {
  it('28-Dec: the item whose connections are shown has a strong card; the cards read a sharper copy', async () => {
    await pumpIn3d(acrossReplies({ [nodeUrl(PUMP)]: { body: PUMP_SINGLES } }))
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
    await pumpIn3d(acrossReplies({ [nodeUrl(PUMP)]: { body: PUMP_SINGLES } }))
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
    const only = 'customer%3A14'
    fakeFetch(acrossReplies({ [`${nodeUrl(PUMP)}&only=${only}`]: { body: { ...PUMP_SINGLES, only: [SAKURA] } } }))
    window.localStorage.setItem('mi.graphView', '3d')
    renderAt(`${placeAddress(PUMP.id)}&only=${only}`, <GraphPage />)
    await waitFor(() => expect(lastGraph()?.ids()).toContain(SAKURA.id))
    const broken = lastGraph()
    broken.graphData = () => { throw new Error('the drawing broke') }
    fireEvent.click(screen.getByRole('button', { name: 'Show connections' }))              // other cards around it
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The picture could not be drawn')
    expect(screen.getByRole('navigation', { name: 'Path' })).toBeInTheDocument()       // the rest of the page stays
    expect(within(alert).getByRole('button', { name: /↩ Back/ })).toBeInTheDocument()
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(lastGraph()).not.toBe(broken))
    await waitFor(() => expect(lastGraph().ids()).toContain(CUSTOMERS))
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
