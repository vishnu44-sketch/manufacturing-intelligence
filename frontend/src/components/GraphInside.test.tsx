// 28-Dec (owner: "when I select related it shows only related; when I click then only it shows whole"): the Knowledge graph
// INSIDE (a double-click, a row of a list: only what is related to the cards the user came through) and ACROSS (Show
// connections: the whole card, for everyone), in 2D and 3D, from every kind of card; the line that says it, the way back one
// place at a time, the lists, the address and the PNG. 3d-force-graph and ECharts are fakes; no server.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as chartOption from '../charts/chartOption'
import { PERIOD, node } from '../test/acrossReplies'
import { charts, lastChart } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { graphs, lastGraph } from '../test/fakeForceGraph'
import { connectionsUrl } from '../test/graphPaths'
import { RouterProvider } from '../router'
import { renderAt } from '../test/render'
import type { GraphCategorySum, GraphNode, GraphNodeReply } from '../types'
import GraphPage from './GraphPage'
import { underPlace } from '../charts/besideCard'
import { insideOf, splitView, viewKey } from './graphAcrossData'
import { viewAddress } from './graphData'
import { modelName, viewName } from './GraphConnections'
import { entryState, graphEntry, lastPlace, pathOf } from './graphHistory'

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

const money = (amount: number) => ({ amount, amount_text: amount.toLocaleString('en-IN') })
const PUMP = node('product', '894', 'PR-894-1B', money(120000))
const SAKURA = node('customer', '22', 'Sakura', money(120000))
const PROCON = node('customer', '34', 'Procon', money(990000))
const DIVYA = node('sales_person', '7', 'Divya Nair')
const STATE = node('state', 'Gujarat', 'Gujarat')
const CATEGORY = node('category', 'Procon Pumps', 'Procon Pumps')
const SHAFT = node('item', 'MC-SHAFT', 'Shaft', { item_type: 'Machined component' })
const SHIPS = ['SHP-1', 'SHP-2', 'SHP-3'].map((key) => node('shipment', key, key))
const RFQS = Array.from({ length: 30 }, (_, i) => node('rfq', `RFQ-${i + 1}`, `RFQ-${i + 1}`, { sub: 'Won', category: 'won' }))

type Band = { edge: string; title: string; cards: GraphNode[]; total?: number; lists?: GraphCategorySum[]; same?: boolean }
function answer(middle: GraphNode, bands: Band[], only: GraphNode[] = [], extra: Partial<GraphNodeReply> = {}): GraphNodeReply {
  return {
    node: middle, period: PERIOD, notes: [], neighbours: bands.flatMap((band) => band.cards),
    edges: bands.flatMap(({ edge, cards }) => cards.map((card) => ({ id: `${middle.id}|${edge}|${card.id}`, source: middle.id, target: card.id, type: edge,
      ...(card.amount === null ? {} : { amount: card.amount, amount_text: card.amount_text }) }))),
    groups: bands.map(({ edge, title, cards, total, lists, same }) => ({ edge, band: edge, title, type: cards[0].type, shown: cards.length,
      total: total ?? cards.length, ...(lists ? { categories: lists } : {}), ...(same ? { same_for_all: true } : {}) })),
    ...(only.length ? { only: only.map(({ id, type, type_name, key, label }) => ({ id, type, type_name, key, label })), whole: { total: 1450 }, left_out: [] } : {}),
    ...extra,
  }
}
const list = (key: string, label: string, count: number): GraphCategorySum => ({ key, label, count, products: count, amount: null, amount_text: '' })
const parts: Band = { edge: 'PARTS', title: 'Parts', cards: [SHAFT], same: true }
const WHOLE = answer(PUMP, [{ edge: 'CUSTOMERS', title: 'Customers', cards: [PROCON, { ...SAKURA, ...money(120000) }], total: 14 },
  { edge: 'RFQS', title: 'RFQs', cards: RFQS.slice(0, 25), total: 300, lists: [list('won', 'Won', 200), list('lost', 'Lost', 100)] },
  { edge: 'SHIPMENTS', title: 'Shipments', cards: SHIPS }, parts])
const related = (only: GraphNode[]) => answer(PUMP, [
  { edge: 'RFQS', title: 'RFQs', cards: RFQS.slice(0, 25), total: 30, lists: [list('won', 'Won', 30)] },
  { edge: 'SHIPMENTS', title: 'Shipments', cards: SHIPS.slice(0, 1) }, parts], only)
const start = (card: GraphNode) => answer(card, [{ edge: 'PRODUCTS', title: 'Products', cards: [PUMP] }])

function replies(extra: Replies = {}): Replies {
  const all: Replies = { '/api/graph/types': { body: { period: PERIOD, types: [] } }, [connectionsUrl(PUMP.id)]: { body: WHOLE },
    '/api/graph/search?q=pr-894': { body: { q: 'pr-894', results: [PUMP] } } }
  for (const card of [SAKURA, DIVYA, STATE, CATEGORY, SHAFT, RFQS[0], SHIPS[2]]) {
    all[connectionsUrl(card.id)] = { body: start(card) }
    all[connectionsUrl(PUMP.id, [card.id])] = { body: related([card]) }
  }
  all[connectionsUrl(SHAFT.id, [PUMP.id])] = { body: answer(SHAFT, [{ edge: 'CUSTOMERS', title: 'Customers', cards: [SAKURA] }], [PUMP]) }
  return { ...all, [connectionsUrl(SHIPS[0].id)]: { body: answer(SHIPS[0], [{ edge: 'CUSTOMERS', title: 'Customers', cards: [SAKURA] }, parts]) },
    [connectionsUrl(SHIPS[0].id, [SAKURA.id, PUMP.id])]: { body: answer(SHIPS[0], [{ edge: 'CUSTOMERS', title: 'Customers', cards: [SAKURA] }], [SAKURA, PUMP]) }, ...extra }
}

const quiet = () => act(() => new Promise((done) => { window.setTimeout(done, 600) }))
const address = () => { const all = new URLSearchParams(window.location.search); return [all.getAll('step'), all.getAll('only')] }
const panel = () => screen.getByRole('complementary', { name: 'Node details' })
const pathText = () => within(screen.getByRole('navigation', { name: 'Path' })).getByRole('list').textContent
const line = () => document.querySelector('[data-only]')
const lineButton = () => within(line() as HTMLElement).getByRole('button', { name: 'Show connections' })
const asked = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.map(([url]) => String(url)).filter((url) => url.startsWith('/api/graph/node'))
const on = (name: string) => lastChart().on.mock.calls.find(([event]) => event === name)![1] as (p: unknown) => void
const VIEWS = {
  '3d': {
    cards: () => lastGraph()?.ids() ?? [],
    click: (id: string) => act(() => { lastGraph().click(id) }),
    twice: (id: string) => act(() => { lastGraph().click(id); lastGraph().click(id) }),
    drawings: () => graphs.length,
  },
  '2d': {
    cards: () => ((lastChart()?.option?.series[0].data ?? []) as { id: string }[]).map((one) => one.id),
    click: (id: string) => act(() => { on('click')({ dataType: 'node', data: { id } }) }),
    twice: (id: string) => act(() => {
      on('click')({ dataType: 'node', data: { id } })
      on('click')({ dataType: 'node', data: { id } })
      on('dblclick')({ dataType: 'node', data: { id } })
    }),
    drawings: () => charts.length,
  },
}
async function open(kind: '2d' | '3d', path: string, extra: Replies = {}) {
  const fetch = fakeFetch(replies(extra))
  if (kind === '3d') window.localStorage.setItem('mi.graphView', '3d')
  const page = renderAt(path, <GraphPage />)
  const view = VIEWS[kind]
  await waitFor(() => expect(view.cards().length).toBeGreaterThan(0))
  return { fetch, page, view }
}
const inside = viewAddress(PUMP.id, [SAKURA.id])
const RFQ_LIST = 'within|RFQS||'
const INSIDE = [PUMP.id, RFQ_LIST, SHIPS[0].id, SHAFT.id]
const ALL = [PUMP.id, 'within|CUSTOMERS||', RFQ_LIST, 'within|SHIPMENTS||', SHAFT.id]
const title = () => document.querySelector('[class*="text-[13.5px]"][class*="text-heading"]')?.textContent
/** The way back beside the title, and under the middle card's name (3D). */
const wayBack = (place = 'header') => document.querySelector<HTMLElement>(`[data-view-back="${place}"]`)
const words = (place?: string) => wayBack(place)?.textContent

describe.each(['3d', '2d'] as const)('inside and across (%s)', (kind) => {
  it.each([['a customer', SAKURA], ['a sales person', DIVYA], ['a state', STATE], ['a category', CATEGORY], ['a part', SHAFT], ['an RFQ', RFQS[0]], ['a shipment', SHIPS[2]]])(
    'from %s: a double-click shows only what is related, Show connections the whole card, Back one place at a time', async (_name, from) => {
      const { fetch, view } = await open(kind, viewAddress(from.id))
      expect(view.cards()).toEqual([from.id, PUMP.id])
      expect(line()).toBeNull() // the start: the whole card, no line and no button
      expect(screen.queryByRole('button', { name: /^Show connections/ })).toBeNull()
      await quiet()
      view.twice(PUMP.id)
      await waitFor(() => expect(view.cards()).toEqual(INSIDE))
      expect(asked(fetch).at(-1)).toBe(connectionsUrl(PUMP.id, [from.id]))
      expect(address()).toEqual([[PUMP.id], [from.id]])
      expect(line()).toHaveTextContent(`Only for: ${from.label}`)
      expect(words()).toBe(`↩Back to ${from.label}`)
      expect(lineButton()).toHaveAttribute('title', 'Everything about PR-894-1B, for everyone')
      expect(screen.getAllByRole('button', { name: 'Show connections of PR-894-1B' })).toHaveLength(1) // at the card (3D), in its details (2D)
      if (kind === '3d') expect(document.querySelector('[data-beside]')).toHaveAttribute('data-beside', PUMP.id)
      expect(pathText()).toBe(`Browse${from.label}PR-894-1B`)

      const drawings = view.drawings()
      fireEvent.click(lineButton())
      await waitFor(() => expect(view.cards()).toEqual(ALL))
      expect(view.drawings()).toBe(drawings) // the same canvas
      expect(address()).toEqual([[PUMP.id], []])
      expect(line()).toBeNull() // the whole view alone: its title says it, the button where it came from
      expect(title()).toBe('Everything about PR-894-1B')
      expect(words()).toBe(`↩Back to ${viewName(from.label)}`)
      expect(screen.getByRole('button', { name: '↩ Back' })).toBeInTheDocument()
      expect(words('card')).toBe(kind === '3d' ? words() : undefined)
      expect(screen.queryByRole('button', { name: /^Show connections/ })).toBeNull()
      expect(pathText()).toBe(`Browse${from.label}PR-894-1B`)

      // from there on the path narrows only by that card
      await quiet()
      view.twice(SHAFT.id)
      await waitFor(() => expect(view.cards()[0]).toBe(SHAFT.id))
      expect(address()).toEqual([[SHAFT.id], [PUMP.id]])
      expect(line()).toHaveTextContent('Only for: PR-894-1B')
      expect(words()).toBe('↩Back to PR-894-1B')

      for (const [middle, cards] of [[SHAFT.id, ALL], [PUMP.id, INSIDE], [PUMP.id, [from.id, PUMP.id]]] as const) {
        await quiet()
        view.twice(middle)
        await waitFor(() => expect(view.cards()).toEqual(cards))
        expect(view.drawings()).toBe(drawings)
      }
      expect(line()).toBeNull()
      expect(pathText()).toBe(`Browse${from.label}`)
    }, 30_000)

  it('deeper: all the cards before it narrow; the browser\'s Back is the same way back', async () => {
    const { fetch, view } = await open(kind, viewAddress(SAKURA.id))
    await quiet()
    view.twice(PUMP.id)
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    await quiet()
    view.twice(SHIPS[0].id)
    await waitFor(() => expect(view.cards()[0]).toBe(SHIPS[0].id))
    expect(asked(fetch)).toContain(connectionsUrl(SHIPS[0].id, [SAKURA.id, PUMP.id]))
    expect(line()).toHaveTextContent('Only for: Sakura, PR-894-1B')
    expect(line()!.querySelector('[title]')).toHaveAttribute('title', 'Only for: Sakura, PR-894-1B')
    fireEvent.click(await within(document.querySelector<HTMLElement>('.graph-layout')!).findByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(title()).toBe('Everything about SHP-1'))
    expect(words()).toBe("↩Back to Sakura's view")
    expect(wayBack()).toHaveAttribute('title', 'Back to Sakura')
    act(() => window.history.back())
    await waitFor(() => expect(line()).toHaveTextContent('Only for: Sakura, PR-894-1B'))
    act(() => window.history.back())
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    act(() => window.history.back())
    await waitFor(() => expect(view.cards()).toEqual([SAKURA.id, PUMP.id]))
  }, 20_000)

  it('a card beside it: its details, and Go inside to the related one; no Show connections there', async () => {
    const { view } = await open(kind, viewAddress(SAKURA.id))
    await quiet()
    view.click(PUMP.id)
    const go = await within(panel()).findByRole('button', { name: 'Go inside PR-894-1B' })
    expect(go).toHaveAttribute('title', 'PR-894-1B, only for Sakura')
    expect(screen.queryByRole('button', { name: /Show connections/, hidden: true })).toBeNull()
    fireEvent.click(go)
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    expect(line()).toHaveTextContent('Only for: Sakura')
  })

  it('under the middle card\'s name: whom its numbers are for', async () => {
    const about = () => {
      if (kind === '3d') {
        const graph = lastGraph()
        const group = graph.props.nodeThreeObject(graph.node(graph.ids()[0])) as { children: { userData: { kind: string; about?: string } }[] }
        return group.children.find((one) => one.userData.kind === 'card')!.userData.about
      }
      return /(Only for[^<]*|Everything)<\/text>/.exec(decodeURIComponent(lastChart().option!.series[0].data[0].symbol))?.[1] ?? ''
    }
    const full = () => (kind === '3d' ? lastGraph().props.nodeLabel(lastGraph().node(lastGraph().ids()[0]))
      : lastChart().option!.series[0].data[0].tooltip.show ? lastChart().option!.tooltip.formatter({ data: { id: SHIPS[0].id } }) : '')
    const { view } = await open(kind, viewAddress(SAKURA.id))
    expect(about()).toBe('')                                       // from Search or Browse: nothing
    await quiet()
    view.twice(PUMP.id)
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    expect([about(), full()]).toEqual(['Only for Sakura', ''])
    await quiet()
    view.twice(SHIPS[0].id)
    await waitFor(() => expect(view.cards()[0]).toBe(SHIPS[0].id))
    expect(about()).toBe('Only for Sakura + 1 more')
    expect(full()).toContain('Only for Sakura, PR-894-1B')
    fireEvent.click(await within(document.querySelector<HTMLElement>('.graph-layout')!).findByRole('button', { name: 'Show connections' }))
    await waitFor(() => expect(title()).toBe('Everything about SHP-1'))
    expect(about()).toBe('Everything')
  })

  const SHIP = SHIPS[1]
  const small = (total: number): Band[] => [{ edge: 'CUSTOMERS', title: 'Customers', cards: [SAKURA] }, { edge: 'PRODUCTS', title: 'Products', cards: [PUMP, SHAFT].slice(0, total) }]
  const shipped = viewAddress(SHIP.id, [SAKURA.id])
  const showing = () => screen.queryAllByRole('button', { name: /^Show connections/, hidden: true })
  const wholeReads = (fetch: ReturnType<typeof fakeFetch>) => asked(fetch).filter((url) => url === connectionsUrl(SHIP.id)).length

  it('a single record whose whole card is the same: read once, quietly; no Show connections, only the way back', async () => {
    const { fetch, view } = await open(kind, viewAddress(SAKURA.id), { [connectionsUrl(SAKURA.id)]: { body: answer(SAKURA, [{ edge: 'SHIPMENTS', title: 'Shipments', cards: [SHIP] }]) },
      [connectionsUrl(SHIP.id, [SAKURA.id])]: { body: answer(SHIP, small(1), [SAKURA]) }, [connectionsUrl(SHIP.id)]: { body: answer({ ...SHIP, amount: 5000 }, small(1)) } })
    await quiet()
    view.twice(SHIP.id)
    await waitFor(() => expect(wholeReads(fetch)).toBe(1))
    await quiet()
    expect(showing()).toEqual([])
    expect(words()).toBe('↩Back to Sakura')
    expect(line()).toHaveTextContent(/^Only for: Sakura$/)
    view.click(PUMP.id)
    view.click(SHIP.id)
    await quiet()
    expect([wholeReads(fetch), showing().length]).toEqual([1, 0])
  })

  it('a single record with more in its whole card: the button comes, and opens it at once', async () => {
    const { fetch, view } = await open(kind, shipped, { [connectionsUrl(SHIP.id, [SAKURA.id])]: { body: answer(SHIP, small(1), [SAKURA]) },
      [connectionsUrl(SHIP.id)]: { body: answer(SHIP, small(2)) } })
    await waitFor(() => expect(showing()).toHaveLength(2)) // beside the title, and at the card (3D) or in its details (2D)
    fireEvent.click(showing()[0])
    await waitFor(() => expect(view.cards()).toHaveLength(3))
    expect(title()).toBe('Everything about SHP-2')
    expect(wholeReads(fetch)).toBe(1)
    expect(words()).toBe("↩Back to Sakura's view") // a shared address: the name from the reply, never the key
  })

  it('a single record whose whole card could not be read: the button is there', async () => {
    const { fetch } = await open(kind, shipped, { [connectionsUrl(SHIP.id, [SAKURA.id])]: { body: answer(SHIP, small(1), [SAKURA]) }, [connectionsUrl(SHIP.id)]: { status: 500, body: {} } })
    await waitFor(() => expect(showing()).toHaveLength(2))
    expect(wholeReads(fetch)).toBe(1)
  })

  it('a way back to a card whose name is not known: plain Back, never its key', async () => {
    fakeFetch(replies())
    if (kind === '3d') window.localStorage.setItem('mi.graphView', '3d')
    window.history.pushState(entryState([{ id: 'customer:99', label: '' }], 0, undefined, true), '', viewAddress(PUMP.id))
    render(<RouterProvider><GraphPage /></RouterProvider>)
    await waitFor(() => expect(VIEWS[kind].cards()).toEqual(ALL))
    expect(words()).toBe('↩Back')
    expect(pathText()).toBe('BrowseCustomerPR-894-1B')
  })

  it('any other card: the button at once, nothing more read; its whole card seen before and the same: no button', async () => {
    const { fetch, view } = await open(kind, inside, { [connectionsUrl(PUMP.id)]: { body: related([]) } })
    expect(showing()).toHaveLength(2)
    await quiet()
    expect(asked(fetch)).toEqual([connectionsUrl(PUMP.id, [SAKURA.id])])
    fireEvent.click(lineButton())
    await waitFor(() => expect(title()).toBe('Everything about PR-894-1B'))
    fireEvent.click(wayBack()!)
    await waitFor(() => expect(line()).toHaveTextContent('Only for: Sakura'))
    expect(view.cards()).toEqual(INSIDE)
    expect(showing()).toEqual([])
  })

  it('a list inside: its title, count, search and pages are the related ones; a row goes deeper, Back opens it as it was left', async () => {
    const page = (cards: GraphNode[], total: number) => ({ body: answer(PUMP, [{ edge: 'RFQS', title: 'RFQs', cards, total }], [SAKURA]) })
    const url = (more: string) => `/api/graph/node?type=product&id=894&limit=25&connections=1&band=RFQS${more}&only=customer%3A22`
    const { fetch, view } = await open(kind, viewAddress(PUMP.id, [SAKURA.id]), {
      [url('')]: page(RFQS.slice(0, 25), 30), [url('&offset=25')]: page(RFQS.slice(25), 30),
      [url('&q=RFQ-30')]: page(RFQS.slice(29), 1),
      [connectionsUrl(RFQS[29].id, [SAKURA.id, PUMP.id])]: { body: answer(RFQS[29], [{ edge: 'SHIPMENTS', title: 'Shipments', cards: SHIPS.slice(0, 1) }], [SAKURA, PUMP]) },
    })
    await waitFor(() => expect(view.cards()).toEqual(INSIDE)) // the address alone holds the view
    expect(line()).toHaveTextContent('Only for: Sakura')
    await quiet()
    view.click(RFQ_LIST)
    const popup = await screen.findByRole('dialog', { name: 'RFQs of PR-894-1B for Sakura' })
    await waitFor(() => expect(within(popup).getAllByRole('listitem')).toHaveLength(5))
    expect(popup).toHaveTextContent('30 in all')
    expect(within(popup).queryByRole('button', { name: /Show connections/ })).toBeNull()
    fireEvent.click(within(popup).getByRole('button', { name: 'Show all 30' }))
    await waitFor(() => expect(within(popup).getAllByRole('listitem')).toHaveLength(25))
    fireEvent.click(within(popup).getByRole('button', { name: 'Show more' }))
    await waitFor(() => expect(within(popup).getAllByRole('listitem')).toHaveLength(30))
    fireEvent.change(within(popup).getByRole('searchbox'), { target: { value: 'RFQ-30' } })
    await waitFor(() => expect(popup).toHaveTextContent('1 of 30 found'))
    fireEvent.click(within(popup).getByRole('button', { name: /^RFQ-30/ }))
    await waitFor(() => expect(view.cards()[0]).toBe(RFQS[29].id))
    expect(line()).toHaveTextContent('Only for: Sakura, PR-894-1B')
    expect(asked(fetch).filter((one) => !one.includes('&only=') && one !== connectionsUrl(RFQS[29].id))).toEqual([]) // (a record's whole card is read quietly)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    expect(within(await screen.findByRole('dialog', { name: 'RFQs of PR-894-1B for Sakura' })).getByRole('searchbox', { name: /^Find in RFQs/ })).toHaveValue('RFQ-30')
    expect(address()).toEqual([[PUMP.id], [SAKURA.id]])
  }, 20_000)

  it('products by category: with a category chosen, Show connections in the header opens all of it; Back opens the list as it was', async () => {
    const products = answer(SAKURA, [{ edge: 'BOUGHT', title: 'Products', cards: [PUMP], total: 30, lists: [list('Procon Pumps', 'Procon Pumps', 30)] }])
    products.groups[0].band = undefined
    const { view } = await open(kind, viewAddress(SAKURA.id), { [connectionsUrl(SAKURA.id)]: { body: products },
      [`${connectionsUrl(SAKURA.id)}&band=product`]: { body: products }, [`${connectionsUrl(SAKURA.id)}&band=product&category=Procon+Pumps`]: { body: products } })
    await quiet()
    view.click('within|BOUGHT|product|')
    const popup = await screen.findByRole('dialog', { name: 'Products of Sakura' })
    expect(within(popup).queryByRole('button', { name: /Show connections/ })).toBeNull()
    fireEvent.click(within(popup).getByRole('button', { name: 'Procon Pumps 30' }))
    fireEvent.click(within(popup).getByRole('button', { name: 'Show connections of Procon Pumps' }))
    await waitFor(() => expect(view.cards()).toEqual([CATEGORY.id, PUMP.id]))
    expect(address()).toEqual([[CATEGORY.id], []])
    expect(title()).toBe('Everything about Procon Pumps')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(wayBack()!)
    const again = await screen.findByRole('dialog', { name: 'Products of Sakura' })
    expect(within(again).getByRole('button', { name: 'Procon Pumps 30' })).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('the way back in the picture', () => {
  it.each(['3d', '2d'] as const)('from the start none; inside and across: it goes one place back, in full screen too (%s)', async (kind) => {
    const { view } = await open(kind, viewAddress(SAKURA.id))
    expect(wayBack()).toBeNull()
    await quiet()
    view.twice(PUMP.id)
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    fireEvent.click(screen.getByRole('button', { name: /Full screen/ }))
    fireEvent.click(lineButton())
    await waitFor(() => expect(view.cards()).toEqual(ALL))
    expect(screen.getByRole('dialog', { name: 'Knowledge graph, full screen' })).toContainElement(wayBack())
    fireEvent.click(wayBack(kind === '3d' ? 'card' : 'header')!)
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    fireEvent.click(wayBack(kind === '3d' ? 'card' : 'header')!)
    await waitFor(() => expect(view.cards()).toEqual([SAKURA.id, PUMP.id]))
    expect(wayBack()).toBeNull()
  })

  it('3D: under the middle card Show connections, then the way back; the second one left out where it would cover a card', async () => {
    const { view } = await open('3d', viewAddress(SAKURA.id))
    await quiet()
    view.twice(PUMP.id)
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    await quiet()
    const box = document.querySelector<HTMLElement>('.graph3d-beside')!
    expect(box).toHaveTextContent(/^Show connections↩Back to Sakura$/)
    const graph = lastGraph()
    const draw = () => act(() => { (graph.stage as unknown as { onBeforeRender: () => void }).onBeforeRender() })
    const put = (id: string, x: number, y: number) => Object.assign(graph.node(id), { x, y, z: 0 })
    put(PUMP.id, 400, 200)
    put(RFQ_LIST, 100, 100); put(SHIPS[0].id, 700, 100); put(SHAFT.id, 700, 400)
    draw()
    expect([box.style.visibility, box.dataset.side]).toEqual(['visible', 'below'])
    const spare = box.querySelector<HTMLElement>('[data-more]')!
    expect(spare.style.visibility).toBe('')
    // a card right under the name: neither covers it
    put(SHAFT.id, 400, 270)
    draw()
    expect([box.style.visibility, spare.style.visibility].includes('hidden')).toBe(true)
    expect(words()).toBe('↩Back to Sakura')                                // still beside the title
  })

  it('a hover box only for a record whose name is cut: its whole name, on the lower edge of its own box (3D, 2D)', async () => {
    const LONG = node('customer', '77', 'Sakura Pump Japan Export Trading Division Co., Ltd.')
    await open('3d', viewAddress(PUMP.id), { [connectionsUrl(PUMP.id)]: { body: answer(PUMP, [{ edge: 'CUSTOMERS', title: 'Customers', cards: [LONG] },
      { edge: 'RFQS', title: 'RFQs', cards: RFQS.slice(0, 25), total: 300 }, parts]) } })
    const graph = lastGraph()
    const hoverBox = () => document.querySelector<HTMLElement>('.graph3d-tip')!
    for (const id of graph.ids()) expect(graph.props.nodeLabel(graph.node(id))).toBe('')
    const drawn = (id: string) => (graph.props.nodeThreeObject(graph.node(id)) as { children: { userData: { cut: boolean } }[] }).children[0]
    drawn(LONG.id).userData.cut = true // (the fake canvas says every text is 60 px wide)
    act(() => { graph.hover(RFQ_LIST) })
    expect(hoverBox().hidden).toBe(true)
    act(() => { graph.hover(SHAFT.id) })
    expect(hoverBox().hidden).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: '2D view' }))
    await waitFor(() => expect(VIEWS['2d'].cards()).toHaveLength(4))
    const { series: [{ data }], tooltip } = lastChart().option!
    expect(data.map((one: { tooltip: { show?: boolean } }) => one.tooltip.show)).toEqual([false, undefined, false, false])
    const [, long] = data
    expect(tooltip.formatter({ data: { id: LONG.id } })).toBe(`<div class="chart-tip-label">${LONG.label}</div>`)
    const [x, y] = long.tooltip.position([0, 0], null, null, { x: 40, y: 100, width: 218, height: 72 }, { contentSize: [150, 26] })
    expect([x >= 40, x + 150 <= 258, y > 100 + 72 - 20, y < 100 + 72]).toEqual([true, true, true, true])
  })

  it.each([[true, 'auto'], [false, 'smooth']] as const)('another view with its title out of sight comes into sight, without a move for less motion (%s)', async (less, behavior) => {
    const into = vi.fn()
    Element.prototype.scrollIntoView = into
    const jump = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: less && query.includes('reduce'), addEventListener() {}, removeEventListener() {} }))
    let top = 300
    const at = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(() => ({ top, left: 0, right: 0, bottom: 0, width: 0, height: 0, x: 0, y: top, toJSON() {} }))
    try {
      await open('2d', inside)
      jump.mockClear()
      fireEvent.click(lineButton())                                         // in sight: nothing moves
      await waitFor(() => expect(title()).toBe('Everything about PR-894-1B'))
      await act(() => new Promise((done) => { window.setTimeout(done, 150) }))
      expect(into).not.toHaveBeenCalled()
      top = -200
      fireEvent.click(wayBack()!)
      await waitFor(() => expect(into).toHaveBeenCalledTimes(1))
      expect(into).toHaveBeenCalledWith({ block: 'start', behavior })
      expect(jump).not.toHaveBeenCalled()                                    // (never to the top of the page)
    } finally {
      at.mockRestore()
      vi.unstubAllGlobals()
      delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView
    }
  })
})

describe('the words, the address, the PNG', () => {
  const view = VIEWS['3d']

  it('the same for everyone: only on hover; a group that cannot be narrowed: one short line', async () => {
    const why = 'An RFQ has no sale type, so RFQs cannot be limited to Export.'
    await open('3d', inside, { [connectionsUrl(PUMP.id, [SAKURA.id])]: { body: { ...related([SAKURA]), left_out: [{ type: 'rfq', name: 'RFQs', why }] } } })
    const row = (name: string) => within(panel()).getByRole('button', { name }).closest('li')
    expect(row('Shaft')).toHaveAttribute('title', 'The same for everyone')
    expect(row('SHP-1')).not.toHaveAttribute('title')
    expect(panel()).not.toHaveTextContent('The same for everyone')
    expect(within(panel()).getByText(why)).toBeInTheDocument()
  })

  it('nothing related: a plain sentence and Show connections, which works', async () => {
    await open('3d', inside, { [connectionsUrl(PUMP.id, [SAKURA.id])]: { body: answer(PUMP, [], [SAKURA], { notes: ['Nothing is linked.'] }) } })
    expect(screen.getByText('Nothing of PR-894-1B is linked to Sakura')).toBeInTheDocument()
    expect(panel()).not.toHaveTextContent('Nothing is linked.')
    fireEvent.click(lineButton())
    await waitFor(() => expect(view.cards()).toEqual(ALL))
  })

  it('the numbers in the details are those of the view: said once', async () => {
    const own = { ...SAKURA, ...money(120000) }
    await open('3d', inside, { [connectionsUrl(PUMP.id, [SAKURA.id])]: { body: answer(PUMP, [{ edge: 'CUSTOMERS', title: 'Customers', cards: [own] }], [SAKURA]) } })
    view.click(SAKURA.id)
    const facts = await within(await within(panel()).findByRole('region', { name: 'Card details' })).findByRole('region', { name: 'Facts' })
    expect(facts).toHaveTextContent(/^FactsNet sales1,20,000$/)
  })

  it('a refresh: the same view, its line and its way back; the menu\'s /graph too', async () => {
    const { page } = await open('3d', viewAddress(SAKURA.id))
    await quiet()
    view.twice(PUMP.id)
    await waitFor(() => expect(view.cards()).toEqual(INSIDE))
    fireEvent.click(lineButton())
    await waitFor(() => expect(view.cards()).toEqual(ALL))
    page.unmount()
    renderAt('/graph', <GraphPage />)
    await waitFor(() => expect(title()).toBe('Everything about PR-894-1B'))
    expect(pathText()).toBe('BrowseSakuraPR-894-1B')
    fireEvent.click(wayBack()!)
    await waitFor(() => expect(line()).toHaveTextContent('Only for: Sakura'))
    expect(address()).toEqual([[PUMP.id], [SAKURA.id]])
  })

  it.each([['several step=', '/graph?step=customer%3A22&step=product%3A894'], ['one step=', '/graph?step=product%3A894'],
    ['the card itself as only=', '/graph?step=product%3A894&only=product%3A894']])('an old address (%s): the whole card, no line', async (_name, path) => {
    await open('3d', path)
    await waitFor(() => expect(view.cards()).toEqual(ALL))
    await waitFor(() => expect(address()).toEqual([[PUMP.id], []]))
    expect(line()).toBeNull()
  })

  it('a card picked in the search over a path: whole, without a line', async () => {
    await open('3d', viewAddress(SAKURA.id))
    fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'pr-894' } })
    fireEvent.click(await screen.findByRole('option', { name: /PR-894/ }))
    await waitFor(() => expect(view.cards()).toEqual(ALL))
    expect(line()).toBeNull()
  })

  it('the whole card cannot be read: the related picture stays with the error; Try again goes across', async () => {
    let tries = 0
    await open('3d', inside, { [connectionsUrl(PUMP.id)]: () => (++tries === 1 ? { status: 503, body: { detail: 'Not now.' } } : { body: WHOLE }) })
    fireEvent.click(lineButton())
    const alert = await screen.findByRole('alert')
    expect(view.cards()).toEqual(INSIDE)
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(view.cards()).toEqual(ALL))
  })

  it.each(['3d', '2d'] as const)('the PNG has the Only for line (%s)', async (kind) => {
    const save = vi.spyOn(chartOption, kind === '3d' ? 'downloadImage' : 'downloadPng').mockResolvedValue()
    vi.spyOn(HTMLCanvasElement.prototype, 'toDataURL').mockReturnValue('data:image/png;base64,iVBORw0KGgo=')
    vi.stubGlobal('Image', class { width = 1; height = 1; onload = () => {}; set src(_: string) { queueMicrotask(() => this.onload()) } })
    await open(kind, inside)
    fireEvent.click(screen.getByRole('button', { name: 'Download PNG' }))
    await waitFor(() => expect(save).toHaveBeenCalled())
    expect(save.mock.calls[0].slice(2, 4)).toEqual(['PR-894-1B', 'Only for: Sakura'])
    fireEvent.click(lineButton())
    await waitFor(() => expect(VIEWS[kind].cards()).toEqual(ALL))
    fireEvent.click(screen.getByRole('button', { name: 'Download PNG' }))
    await waitFor(() => expect(save).toHaveBeenCalledTimes(2))
    expect(save.mock.calls[1][2]).toBe('Everything about PR-894-1B')
    vi.unstubAllGlobals()
  })
})

it('the name of the view it came from: short, whole words, without Co., Ltd.', () => {
  expect(viewName('Sakura Pump Japan Co., Ltd.')).toBe("Sakura Pump Japan's view")
  expect(viewName('Aurora Hydraulics Private Limited')).toBe("Aurora Hydraulics' view")
  expect(viewName('Procon Pump PR-894-1B 7.5kW (415V 50Hz)')).toBe("Procon Pump PR-894-1B's view")
  expect(viewName('Divya Nair')).toBe("Divya Nair's view")
  expect(['Procon Pump PR-894-1B 7.5kW (415V 50Hz)', 'Trochoid pump HM-292-3A 0.75kW', 'Coolant unit'].map(modelName)).toEqual(['PR-894-1B', 'HM-292-3A', ''])
})

it('the middle card\'s button stands right under its name; not on another card, not out of the picture', () => {
  const disc = { left: 360, right: 440, top: 100, bottom: 180 }
  const name = { left: 320, right: 480, top: 184, bottom: 214 }
  const size = { width: 140, height: 28 }
  const area = { left: 0, right: 800, top: 0, bottom: 500 }
  expect(underPlace(disc, [disc, name], size, area)).toEqual({ x: 330, y: 218, side: 'below' })
  expect(underPlace(disc, [disc, name], size, area, [{ left: 460, right: 600, top: 230, bottom: 270 }])).toBeNull()
  expect(underPlace(disc, [disc, name], size, { ...area, bottom: 240 })).toBeNull()
  expect(underPlace({ ...disc, left: 40, right: 110 }, [], size, area)).toMatchObject({ x: 6 }) // a phone: at the edge
})

it('the notes: at most 6 cards before it, a card once; broken notes are not read', () => {
  const steps = Array.from({ length: 7 }, (_, i) => `rfq:${i}`)
  expect(insideOf('product:1', steps, 'customer:2')).toEqual([...steps.slice(2), 'product:1'])
  expect(insideOf('product:1', ['customer:2', 'product:1'], 'customer:2')).toEqual(['product:1'])
  expect(splitView(viewKey('product:1', ['customer:2']))).toEqual({ id: 'product:1', only: ['customer:2'] })
  const trail = [{ id: 'product:1', label: 'P', only: ['customer:2'] }, { id: 'product:1', label: 'P', only: ['customer:2'] }, { id: 'product:1', label: 'P', across: true }]
  expect(pathOf(trail, 'rfq:1').map((one) => one.at)).toEqual([2])
  window.history.replaceState(entryState(trail, 1, undefined, true), '')
  expect(graphEntry()).toMatchObject({ trail, linked: 1, across: true })
  window.history.replaceState({ graph: { trail: [{ id: 'product:1', label: 'P', only: 'x' }] } }, '')
  expect(graphEntry().trail).toEqual([])
  window.sessionStorage.setItem('mi.graphPlace', JSON.stringify({ id: 'product:1', only: ['customer:2'], trail }))
  expect(lastPlace()).toEqual({ id: 'product:1', only: ['customer:2'], trail })
})
