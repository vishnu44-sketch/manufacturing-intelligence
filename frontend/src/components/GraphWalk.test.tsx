// 28-Dec (owner: "we don't want to control the user, they can go any place"): the Knowledge graph from card to card, in 2D and
// 3D. A card with its connections at once (no chain); a click: its details, the picture stays; a double-click or Show
// connections: that card in the middle; a list opens in its place; a double-click on the middle card, Back and the browser's
// Back: one place back, as it was left; the path; old addresses; a walk customer > RFQ > shipment > serial > product > part >
// supplier and back. 3d-force-graph and ECharts are fakes; no server.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BACK, JUNCTION, MORE } from '../charts/Graph3D'
import { PERIOD, node } from '../test/acrossReplies'
import { charts, lastChart } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { graphs, lastGraph } from '../test/fakeForceGraph'
import { connectionsUrl } from '../test/graphPaths'
import { renderAt } from '../test/render'
import type { GraphCategorySum, GraphNode, GraphNodeReply } from '../types'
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
})

const SAKURA = node('customer', '14', 'Sakura', { amount: 2500000, amount_text: '25,00,000.00' })
const facts = (value: string) => [{ label: 'Status', value, source: 'simulated' as const }]
const rfqs = (from: number, count: number, key: string, word: string) => Array.from({ length: count }, (_, i) =>
  node('rfq', `RFQ-${from + i}`, `RFQ-${from + i}`, { sub: `${word} · 2 lines`, category: key, facts: facts(word), simulated: true }))
const WON = rfqs(100, 12, 'won', 'Won')
const LOST = rfqs(200, 25, 'lost', 'Lost')
const SHIP = node('shipment', 'SHP-1', 'SHP-1', { simulated: true, facts: facts('Delivered') })
const SERIAL = node('serial', 'SN-1', 'SN-1', { simulated: true })
const PUMP = node('product', '879', 'Trochoid pump TP-120')
const SHAFT = node('item', 'MC-SHAFT', 'Shaft', { item_type: 'Machined component', simulated: true })
const MILL = node('supplier', 'SUP01', 'Precision Mills', { simulated: true })
const REKHA = node('sales_person', '5', 'Rekha')
const LISTS: GraphCategorySum[] = [['won', 'Won', 12, 5000000], ['lost', 'Lost', 38, 9000000]].map(([key, label, count, amount]) => ({
  key: String(key), label: String(label), count: Number(count), products: Number(count), amount: Number(amount), amount_text: String(amount) }))

type Band = [edge: string, title: string, cards: GraphNode[], total?: number, lists?: GraphCategorySum[]]
function answer(middle: GraphNode, bands: Band[]): GraphNodeReply {
  return {
    node: middle, period: PERIOD, notes: [], neighbours: bands.flatMap((band) => band[2]),
    edges: bands.flatMap(([edge, , cards]) => cards.map((card) => ({ id: `${middle.id}|${edge}|${card.id}`, source: middle.id, target: card.id, type: edge }))),
    groups: bands.map(([edge, title, cards, total, categories]) => ({ edge, band: edge, title, type: cards[0].type, shown: cards.length,
      total: total ?? cards.length, simulated: true, ...(categories ? { categories } : {}) })),
  }
}
const listUrl = (key: string) => `${connectionsUrl(SAKURA.id)}&band=RFQS&category=${key}`
const card = (key: string) => `within|RFQS||${key}`

function replies(extra: Replies = {}): Replies {
  return {
    '/api/graph/types': { body: { period: PERIOD, types: [] } },
    '/api/graph/search?q=trochoid': { body: { q: 'trochoid', results: [PUMP] } },
    [connectionsUrl(SAKURA.id)]: { body: answer(SAKURA, [['RFQS', 'RFQs', LOST, 50, LISTS], ['HANDLED_BY', 'Sales people', [REKHA]]]) },
    [listUrl('won')]: { body: answer(SAKURA, [['RFQS', 'RFQs', WON, 12]]) },
    [listUrl('lost')]: { body: answer(SAKURA, [['RFQS', 'RFQs', LOST, 38]]) },
    [connectionsUrl(WON[0].id)]: { body: answer(WON[0], [['SHIPPED_IN', 'Shipments', [SHIP]], ['RFQ_FROM', 'Customer', [SAKURA]]]) },
    [connectionsUrl(SHIP.id)]: { body: answer(SHIP, [['CARRIED', 'Serials', [SERIAL]]]) },
    [connectionsUrl(SERIAL.id)]: { body: answer(SERIAL, [['FOR_PRODUCT', 'Product', [PUMP]]]) },
    [connectionsUrl(PUMP.id)]: { body: answer(PUMP, [['PARTS', 'Parts', [SHAFT]]]) },
    [connectionsUrl(SHAFT.id)]: { body: answer(SHAFT, [['SUPPLIED_BY', 'Suppliers', [MILL]]]) },
    [connectionsUrl(MILL.id)]: { body: answer(MILL, [['SUPPLIES', 'Supplies', [SHAFT]]]) },
    [connectionsUrl(REKHA.id)]: { body: answer(REKHA, [['HANDLED_BY', 'Customers', [SAKURA]]]) },
    ...extra,
  }
}

const quiet = () => act(() => new Promise((done) => { window.setTimeout(done, 600) })) // past the rest of a double-click
const address = () => new URLSearchParams(window.location.search).getAll('step')
const panel = () => screen.getByRole('complementary', { name: 'Node details' })
const pathText = () => within(screen.getByRole('navigation', { name: 'Path' })).getByRole('list').textContent
const asked = (fetch: ReturnType<typeof fakeFetch>, url: string) => fetch.mock.calls.filter(([u]) => String(u) === url).length

/** The drawing on the screen, 2D or 3D: the cards in it, a click, a double-click, its extra cards. */
const VIEWS = {
  '3d': {
    cards: () => (lastGraph()?.ids() ?? []).filter((id: string) => ![JUNCTION, MORE, BACK].some((head) => id.startsWith(head))),
    click: (id: string) => act(() => { lastGraph().click(id) }),
    twice: (id: string) => act(() => { lastGraph().click(id); lastGraph().click(id) }),
    more: `${MORE}RFQS||in|won`, back: `${BACK}RFQS||in|won`,
  },
  '2d': {
    cards: () => ((lastChart()?.option?.series[0].data ?? []) as { id: string }[]).map((one) => one.id).filter((id) => !/^(j|cap|more|back):/.test(id)),
    click: (id: string) => act(() => { on('click')({ dataType: 'node', data: { id } }) }),
    twice: (id: string) => act(() => {
      on('click')({ dataType: 'node', data: { id } })
      on('click')({ dataType: 'node', data: { id } })
      on('dblclick')({ dataType: 'node', data: { id } })
    }),
    more: 'more:RFQS||in|won', back: 'back:RFQS||in|won',
  },
}
const on = (name: string) => lastChart().on.mock.calls.find(([event]) => event === name)![1] as (p: unknown) => void

async function open(kind: '2d' | '3d', path = placeAddress(SAKURA.id), extra: Replies = {}) {
  const fetch = fakeFetch(replies(extra))
  if (kind === '3d') window.localStorage.setItem('mi.graphView', '3d')
  const page = renderAt(path, <GraphPage />)
  return { fetch, page, view: VIEWS[kind] }
}

describe.each(['2d', '3d'] as const)('from card to card (%s)', (kind) => {
  it('a card with its connections at once; a click shows a card\'s details and leaves the picture', async () => {
    const { fetch, view } = await open(kind)
    await waitFor(() => expect(view.cards()).toEqual([SAKURA.id, card('won'), card('lost'), REKHA.id]))
    expect(fetch.mock.calls.some(([url]) => /lifecycle\?|graph\/path/.test(String(url)))).toBe(false)
    expect(document.body.textContent).not.toMatch(/chain|next stage|demo|simulated|synthetic|sample/i)
    view.click(REKHA.id)
    expect(await within(panel()).findByRole('region', { name: 'Card details' })).toHaveTextContent('Rekha')
    expect(view.cards()).toHaveLength(4)
    expect(address()).toEqual([SAKURA.id])
    expect(within(panel()).getByRole('button', { name: 'Show connections of Rekha' })).toBeInTheDocument()
  })

  it('a list opens in its place: 5 of its cards, "+5 more", and back to all lists', async () => {
    const { fetch, view } = await open(kind)
    await waitFor(() => expect(view.cards()).toContain(card('won')))
    view.click(card('won'))
    await waitFor(() => expect(view.cards()).toEqual([SAKURA.id, ...WON.slice(0, 5).map((one) => one.id), REKHA.id]))
    expect(address()).toEqual([SAKURA.id])
    view.click(view.more)
    await waitFor(() => expect(view.cards()).toHaveLength(12))
    view.click(view.back)
    await waitFor(() => expect(view.cards()).toContain(card('lost')))
    view.click(card('won'))
    await waitFor(() => expect(view.cards()).toContain(WON[0].id))
    expect(asked(fetch, listUrl('won'))).toBe(1)
  })

  it('customer > RFQ list > RFQ > shipment > serial > product > part > supplier, and all the way back by double-click', async () => {
    const { view } = await open(kind)
    await waitFor(() => expect(view.cards()).toContain(card('won')))
    view.click(card('won'))
    await waitFor(() => expect(view.cards()).toContain(WON[0].id))
    view.click(view.more)
    await waitFor(() => expect(view.cards()).toHaveLength(12))
    const steps = [WON[0], SHIP, SERIAL, PUMP, SHAFT, MILL]
    for (const step of steps) {
      await quiet()
      view.twice(step.id)
      await waitFor(() => expect(view.cards()[0]).toBe(step.id))
      expect(address()).toEqual([step.id])
    }
    // six places before it: the path is shortened in the middle, "..." shows it whole
    expect(pathText()).toBe('BrowseSakura…SN-1Trochoid pump TP-120ShaftPrecision Mills')
    fireEvent.click(screen.getByRole('button', { name: 'Show 2 more steps of the path' }))
    expect(pathText()).toBe('BrowseSakuraRFQ-100SHP-1SN-1Trochoid pump TP-120ShaftPrecision Mills')
    for (const [i, back] of [...steps].reverse().entries()) {
      await quiet()
      view.twice(back.id)
      await waitFor(() => expect(view.cards()[0]).toBe(i < 5 ? steps[4 - i].id : SAKURA.id))
    }
    // the first place as it was left: the list open with 10 cards, the RFQ selected
    expect(view.cards()).toEqual([SAKURA.id, ...WON.slice(0, 10).map((one) => one.id), REKHA.id])
    expect(within(panel()).getByRole('region', { name: 'Card details' })).toHaveTextContent('RFQ-100')
    // and no place before it: a double-click does nothing, Back goes to Browse
    await quiet()
    view.twice(SAKURA.id)
    await quiet()
    expect(view.cards()[0]).toBe(SAKURA.id)
    expect(address()).toEqual([SAKURA.id])
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('region', { name: 'Browse' })).getByRole('button', { name: /Back to Sakura/ }))
    await waitFor(() => expect(view.cards()).toHaveLength(12))
  }, 30_000)
})

describe('back, the path and old addresses', () => {
  const view = VIEWS['3d']
  const goTo = async (label: string, id: string) => {
    await quiet()
    fireEvent.doubleClick(within(panel()).getByRole('button', { name: label }))
    await waitFor(() => expect(view.cards()[0]).toBe(id))
  }
  const openList = async () => {
    fireEvent.click(await within(await screen.findByRole('complementary', { name: 'Node details' })).findByRole('button', { name: 'Won' }))
    await within(panel()).findByRole('button', { name: WON[0].label })
  }

  it('the browser\'s Back and the page\'s Back are the same place, a double press never goes two', async () => {
    await open('3d')
    await openList()
    await goTo(WON[0].label, WON[0].id)
    await goTo(SHIP.label, SHIP.id)
    act(() => window.history.back())
    await waitFor(() => expect(view.cards()[0]).toBe(WON[0].id))
    await goTo(SHIP.label, SHIP.id)
    const back = screen.getByRole('button', { name: '↩ Back' })
    expect(back).toHaveAttribute('title', 'Back to RFQ-100')
    act(() => { fireEvent.click(back); fireEvent.click(back) })
    await waitFor(() => expect(view.cards()[0]).toBe(WON[0].id))
    await quiet()
    expect(address()).toEqual([WON[0].id])
    act(() => window.history.back())
    await waitFor(() => expect(view.cards()).toContain(WON[4].id)) // the list still open
  })

  it('a click on a step of the path goes there', async () => {
    await open('3d')
    await openList()
    await goTo(WON[0].label, WON[0].id)
    await goTo(SHIP.label, SHIP.id)
    await goTo(SERIAL.label, SERIAL.id)
    expect(pathText()).toBe('BrowseSakuraRFQ-100SHP-1SN-1')
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Path' })).getByRole('button', { name: 'RFQ-100' }))
    await waitFor(() => expect(view.cards()[0]).toBe(WON[0].id))
    expect(pathText()).toBe('BrowseSakuraRFQ-100')
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    await waitFor(() => expect(view.cards()[0]).toBe(SAKURA.id))
    expect(pathText()).toBe('BrowseSakura')
  })

  it('after a refresh and from the menu: the same place, its open list and its way back', async () => {
    const { page } = await open('3d')
    await openList()
    await goTo(WON[0].label, WON[0].id)
    page.unmount()                                                  // a refresh: the entry's notes stay in the browser
    renderAt(window.location.pathname, <GraphPage />)               // (and the menu's /graph alone)
    await waitFor(() => expect(view.cards()[0]).toBe(WON[0].id))
    expect(address()).toEqual([WON[0].id])
    expect(pathText()).toBe('BrowseSakuraRFQ-100')
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    await waitFor(() => expect(view.cards()).toContain(WON[4].id))
    expect(address()).toEqual([SAKURA.id])
  })

  it.each([
    ['an old chain of several steps', placeAddress(SAKURA.id, WON[0].id, SHIP.id), SHIP.id],
    ['an old chain that ends on an actual build', placeAddress(SAKURA.id, `${PUMP.id}#again`), PUMP.id],
    ['one card (Lifecycle, Machine Health)', `/graph?step=${SAKURA.id}`, SAKURA.id],
  ])('%s opens its last card with its connections', async (_name, path, id) => {
    await open('3d', path)
    await waitFor(() => expect(view.cards()[0]).toBe(id))
    expect(view.cards().length).toBeGreaterThan(1)
    await waitFor(() => expect(address()).toEqual([id]))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('a search pick over a place joins the path; the picture before it stays until the new one is read', async () => {
    let send = (_: Response) => {}
    const { fetch } = await open('3d')
    await waitFor(() => expect(view.cards()[0]).toBe(SAKURA.id))
    const plain = fetch.getMockImplementation()!
    fetch.mockImplementation((url: string, init?: RequestInit) => (url === connectionsUrl(PUMP.id)
      ? new Promise<Response>((resolve) => { send = resolve }) : plain(url, init)))
    fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'trochoid' } })
    fireEvent.click(await screen.findByRole('option', { name: /Trochoid pump/ }))
    await waitFor(() => expect(screen.getByText(/^Please wait - opening/)).toBeInTheDocument())
    expect(view.cards()[0]).toBe(SAKURA.id)
    await act(async () => send(new Response(JSON.stringify(replies()[connectionsUrl(PUMP.id)] && answer(PUMP, [['PARTS', 'Parts', [SHAFT]]])), { status: 200 })))
    await waitFor(() => expect(view.cards()[0]).toBe(PUMP.id))
    expect(pathText()).toBe('BrowseSakuraTrochoid pump TP-120')
  })

  it('a card that cannot be read: the picture stays with the error; Try again opens it', async () => {
    let tries = 0
    await open('3d', placeAddress(SAKURA.id), { [connectionsUrl(REKHA.id)]: () => (++tries === 1
      ? { status: 503, body: { detail: 'Not now.' } } : { body: answer(REKHA, [['HANDLED_BY', 'Customers', [SAKURA]]]) }) })
    await waitFor(() => expect(view.cards()).toContain(REKHA.id))
    await quiet()
    view.twice(REKHA.id)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Rekha: Not now.')
    expect(view.cards()[0]).toBe(SAKURA.id)
    expect(address()).toEqual([SAKURA.id])
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(view.cards()[0]).toBe(REKHA.id))
    await quiet()
    view.twice(REKHA.id)
    await waitFor(() => expect(view.cards()[0]).toBe(SAKURA.id))
  })

  it('no connections: the card alone and a short line, never an empty page', async () => {
    await open('3d', placeAddress(MILL.id), { [connectionsUrl(MILL.id)]: { body: { ...answer(MILL, []), neighbours: [], edges: [], groups: [] } } })
    await waitFor(() => expect(view.cards()).toEqual([MILL.id]))
    expect(screen.getByText('No connections for this card.')).toBeInTheDocument()
    expect(screen.getByText('No connections for Precision Mills')).toBeInTheDocument()
  })
})
