// 28-Dec: the list popup of the Knowledge graph (GraphListPopup.tsx) in 2D and 3D: a list card and the panel's rows open it with
// all of the group; its filters (won, lost ...) with their counts, one at a time, together with the search; the picture behind
// stays; the first 5 rows, 10 more, all of them page by page, loading / empty / error; a row goes there, Back opens the popup as it was left, the next Back
// closes it; X, Escape, a click outside; focus; full screen; and the cards that no longer move. No server.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PERIOD, node } from '../test/acrossReplies'
import { charts, lastChart } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { graphs, lastGraph } from '../test/fakeForceGraph'
import { connectionsUrl } from '../test/graphPaths'
import { renderAt } from '../test/render'
import type { GraphCategorySum, GraphNode, GraphNodeReply } from '../types'
import GraphPage from './GraphPage'
import { type AcrossCard, orderWords } from './graphAcrossData'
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
const fact = (label: string, value: string) => ({ label, value, source: 'simulated' as const })
const rfqs = (from: number, count: number, key: string, word: string) => Array.from({ length: count }, (_, i) => node('rfq', `RFQ-${from + i}`, `RFQ-${from + i}`, {
  sub: `${word} · 2 lines`, category: key, simulated: true, amount: 1250000, amount_text: '12,50,000.00',
  facts: [fact('Status', word), fact('Enquiry', '04-May-2026'), fact('Lines', '2')] }))
const WON = rfqs(100, 60, 'won', 'Won')
const LOST = rfqs(200, 3, 'lost', 'Lost')
const PEOPLE = Array.from({ length: 9 }, (_, i) => node('sales_person', String(i + 1), `Person ${i + 1}`))
const SHIP = node('shipment', 'SHP-1', 'SHP-1', { simulated: true })
const LISTS: GraphCategorySum[] = [['won', 'Won', 60, 5000000], ['lost', 'Lost', 3, 900000]].map(([key, label, count, amount]) => ({
  key: String(key), label: String(label), count: Number(count), products: Number(count), amount: Number(amount), amount_text: String(amount) }))

type Band = [edge: string, title: string, cards: GraphNode[], total?: number, lists?: GraphCategorySum[]]
function answer(middle: GraphNode, bands: Band[]): GraphNodeReply {
  return {
    node: middle, period: PERIOD, notes: [], neighbours: bands.flatMap((band) => band[2]),
    edges: bands.flatMap(([edge, , cards]) => cards.map((card) => ({ id: `${middle.id}|${edge}|${card.id}`, source: middle.id, target: card.id, type: edge }))),
    groups: bands.map(([edge, title, cards, total, categories]) => ({ edge, band: edge, title, type: cards[0]?.type ?? 'rfq', shown: cards.length,
      total: total ?? cards.length, simulated: true, ...(categories ? { categories } : {}) })),
  }
}
const page = (cards: GraphNode[], total: number) => ({ body: answer(SAKURA, [['RFQS', 'RFQs', cards, total]]) })
/** (the parts in the order api.graphConnections writes them: read from the calls when a test fails) */
const listUrl = (key: string, more: { offset?: number; q?: string } = {}) => {
  const url = new URLSearchParams({ band: 'RFQS' })
  if (more.offset) url.set('offset', String(more.offset))
  if (more.q) url.set('q', more.q)
  if (key) url.set('category', key)
  return `${connectionsUrl(SAKURA.id)}&${url.toString()}`
}
const RFQ_LIST = 'within|RFQS||'
const PEOPLE_LIST = 'within|HANDLED_BY||'
const CARDS = [SAKURA.id, RFQ_LIST, PEOPLE_LIST]
const ANY = [...LOST, ...WON]

function replies(extra: Replies = {}): Replies {
  return {
    '/api/graph/types': { body: { period: PERIOD, types: [] } },
    [connectionsUrl(SAKURA.id)]: { body: answer(SAKURA, [['RFQS', 'RFQs', LOST, 63, LISTS], ['HANDLED_BY', 'Sales people', PEOPLE]]) },
    [listUrl('')]: page(ANY.slice(0, 25), 63),
    [listUrl('', { q: '13' })]: page(WON.slice(30, 40), 10),
    [listUrl('lost')]: page(LOST, 3),
    [listUrl('won')]: page(WON.slice(0, 25), 60),
    [listUrl('won', { offset: 25 })]: page(WON.slice(25, 50), 60),
    [listUrl('won', { offset: 50 })]: page(WON.slice(50), 60),
    [listUrl('won', { q: '13' })]: page(WON.slice(30, 40), 10),
    [listUrl('won', { q: 'zzz' })]: page([], 0),
    [`${connectionsUrl(SAKURA.id)}&band=HANDLED_BY`]: { body: answer(SAKURA, [['HANDLED_BY', 'Sales people', PEOPLE]]) },
    [connectionsUrl(WON[31].id)]: { body: answer(WON[31], [['SHIPPED_IN', 'Shipments', [SHIP]]]) },
    ...extra,
  }
}

const quiet = (ms = 600) => act(() => new Promise((done) => { window.setTimeout(done, ms) }))
const address = () => new URLSearchParams(window.location.search).getAll('step')
const panel = () => screen.getByRole('complementary', { name: 'Node details', hidden: true })
const popup = (name = 'RFQs of Sakura') => screen.findByRole('dialog', { name })
const closed = () => waitFor(() => expect(document.querySelector('[data-graph-list]')).toBeNull())
/** The filters of the popup: 'Won 60' ..., and the one chosen. */
const filters = (box: HTMLElement) => within(within(box).getByRole('group', { name: 'Show only' })).getAllByRole('button')
const chosen = (box: HTMLElement) => filters(box).filter((one) => one.getAttribute('aria-pressed') === 'true').map((one) => one.textContent)
const choose = (box: HTMLElement, name: string) => fireEvent.click(within(box).getByRole('button', { name }))
const rows = async (name?: string) => within(await popup(name)).getAllByRole('listitem').length
/** The buttons under the rows, and the line above them. */
const buttons = (box: HTMLElement) => [...box.querySelectorAll('[data-list-more] button')].map((one) => one.textContent)
const order = (box: HTMLElement) => box.querySelector('[data-list-order]')?.textContent ?? ''
const more = (box: HTMLElement, name = 'Show 10 more') => fireEvent.click(within(box).getByRole('button', { name }))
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

async function open(kind: '2d' | '3d', extra: Replies = {}) {
  const fetch = fakeFetch(replies(extra))
  if (kind === '3d') window.localStorage.setItem('mi.graphView', '3d')
  const shown = renderAt(placeAddress(SAKURA.id), <GraphPage />)
  const view = VIEWS[kind]
  await waitFor(() => expect(view.cards()).toEqual(CARDS))
  return { fetch, shown, view }
}

describe.each(['2d', '3d'] as const)('a list in a popup (%s)', (kind) => {
  it('a list card opens it with all of the group: title, total, filters, the cursor in the search box, rows; the picture stays', async () => {
    const { view } = await open(kind)
    const [before, drawings] = [view.cards(), view.drawings()]
    view.click(RFQ_LIST)
    const box = await popup()
    await waitFor(() => expect(within(box).getAllByRole('listitem')).toHaveLength(5))
    expect(box).toHaveTextContent('63 in all')
    expect(buttons(box)).toEqual(['Show 10 more', 'Show all 63'])
    expect(filters(box).map((one) => one.textContent)).toEqual(['All 63', 'Won 60', 'Lost 3'])
    expect(chosen(box)).toEqual(['All 63'])
    expect(within(box).queryByRole('button', { name: /Show connections/ })).toBeNull()         // (only for a product category)
    expect(within(box).getByRole('searchbox', { name: 'Find in RFQs of Sakura' })).toHaveFocus()
    expect(within(box).getAllByRole('listitem')[3]).toHaveTextContent('RFQ-100Won · enquiry 04-May-2026 · 2 linesINR 12.5 L')
    expect([view.cards(), view.drawings(), address()]).toEqual([before, drawings, [SAKURA.id]])
    expect(document.body.textContent).not.toMatch(/demo|simulated|synthetic|sample/i)
    // the facts of a row, without leaving
    fireEvent.click(within(box).getByRole('button', { name: 'Details of RFQ-101' }))
    expect(within(box).getByLabelText('Facts of RFQ-101')).toHaveTextContent('Enquiry04-May-2026')
    expect(view.cards()).toEqual(before)
  })

  it('a group without lists of its own: no filters; a double-click opens it too', async () => {
    const { view } = await open(kind)
    view.twice(PEOPLE_LIST)
    await waitFor(async () => expect(await rows('Sales people of Sakura')).toBe(5))
    const box = await popup('Sales people of Sakura')
    expect([buttons(box), order(box)]).toEqual([['Show all 9'], '5 of 9'])          // (6 to 15; no amounts: nothing claimed)
    within(box).getByRole('button', { name: 'Show all 9' }).focus()
    fireEvent.click(within(box).getByRole('button', { name: 'Show all 9' }))
    expect(within(box).getAllByRole('listitem')).toHaveLength(9)
    expect([buttons(box), order(box)]).toEqual([[], ''])
    expect(within(box).getByRole('button', { name: /^Person 6/ })).toHaveFocus()     // the button is gone: the first new row
    expect(document.querySelector('[data-list-filters]')).toBeNull()
    expect(view.cards()).toEqual(CARDS)
  })

  it('a filter: only those rows, one at a time, the counts stay those of the group; All again: read once', async () => {
    const { fetch, view } = await open(kind)
    view.click(RFQ_LIST)
    const box = await popup()
    choose(box, 'Lost 3')
    await waitFor(async () => expect(await rows()).toBe(3))
    expect([chosen(box), within(box).getByRole('status').textContent]).toEqual([['Lost 3'], '3 of 63'])
    expect([buttons(box), order(box)]).toEqual([[], 'By amount'])                    // 5 or fewer: nothing to ask for
    choose(box, 'Won 60')
    await waitFor(async () => expect(await rows()).toBe(5))
    expect([buttons(box), order(box)]).toEqual([['Show 10 more', 'Show all 60'], 'Top 5 by amount'])
    expect(filters(box).map((one) => one.textContent)).toEqual(['All 63', 'Won 60', 'Lost 3'])
    const calls = fetch.mock.calls.length
    choose(box, 'All 63')
    expect(within(box).getByRole('status')).toHaveTextContent('63 in all')
    expect(fetch.mock.calls.length).toBe(calls)
    expect(view.cards()).toEqual(CARDS)
  })

  it('5, 15, 25 ... rows, then all; what the first rows are is said; a filter starts at its own 5; Back opens it with as many rows', async () => {
    const { fetch, view } = await open(kind, { [listUrl('', { offset: 25 })]: page(ANY.slice(25, 50), 63), [connectionsUrl(WON[8].id)]: { body: answer(WON[8], [['SHIPPED_IN', 'Shipments', [SHIP]]]) } })
    view.click(RFQ_LIST)
    const box = await popup()
    await waitFor(async () => expect(await rows()).toBe(5))
    expect(order(box)).toBe('Top 5 by amount')
    const calls = fetch.mock.calls.length
    const button = within(box).getByRole('button', { name: 'Show 10 more' })
    button.focus()
    more(box)
    expect([await rows(), order(box)]).toEqual([15, 'Top 15 by amount'])
    expect(button).toHaveFocus()
    more(box)
    expect([await rows(), order(box), fetch.mock.calls.length]).toEqual([25, 'Top 25 by amount', calls]) // (all of the first page)
    const area = box.querySelector('[data-list-rows]') as HTMLElement
    fireEvent.scroll(area)                                        // never by itself before "Show all"
    await quiet(100)
    expect([await rows(), fetch.mock.calls.length]).toEqual([25, calls])
    more(box)
    expect(within(box).getByRole('button', { name: 'Loading more…' })).toHaveAttribute('aria-busy', 'true')
    await waitFor(async () => expect(await rows()).toBe(35))
    expect([order(box), buttons(box)]).toEqual(['Top 35 by amount', ['Show 10 more', 'Show all 63']])
    choose(box, 'Won 60')
    await waitFor(() => expect(within(box).getAllByRole('listitem')[0]).toHaveTextContent('RFQ-100'))
    await waitFor(async () => expect(await rows()).toBe(5))
    more(box)
    expect(await rows()).toBe(15)
    fireEvent.click(within(box).getByRole('button', { name: /^RFQ-108/ }))
    await waitFor(() => expect(view.cards()[0]).toBe(WON[8].id))
    act(() => window.history.back())
    const again = await popup()
    expect([within(again).getAllByRole('listitem').length, order(again), chosen(again)]).toEqual([15, 'Top 15 by amount', ['Won 60']])
    expect(buttons(again)).toEqual(['Show 10 more', 'Show all 60'])
  })

  it('a filter, a search, a row: that record in the middle; Back: the popup as it was left; Back again: closed', async () => {
    const { view } = await open(kind)
    const before = view.cards()
    view.click(RFQ_LIST)
    const box = await popup()
    choose(box, 'Won 60')
    fireEvent.change(within(box).getByRole('searchbox'), { target: { value: '13' } })
    await waitFor(() => expect(box).toHaveTextContent('10 of 60 found'))
    expect(await rows()).toBe(10)
    fireEvent.click(within(box).getByRole('button', { name: /^RFQ-131/ }))
    await waitFor(() => expect(view.cards()).toEqual([WON[31].id, SHIP.id]))
    await closed()
    expect(address()).toEqual([WON[31].id])
    expect(within(screen.getByRole('navigation', { name: 'Path' })).getByRole('list').textContent).toBe('BrowseSakuraRFQ-131')
    await quiet()
    view.twice(WON[31].id)                                        // a double-click on the middle card: one place back
    await waitFor(() => expect(view.cards()).toEqual(before))
    const again = await popup()
    expect(within(again).getByRole('searchbox')).toHaveValue('13')
    expect(chosen(again)).toEqual(['Won 60'])
    expect(within(again).getAllByRole('listitem')).toHaveLength(10)
    act(() => window.history.back())
    await closed()
    expect([view.cards(), address()]).toEqual([before, [SAKURA.id]])
  })
})

describe('in the popup', () => {
  const view = VIEWS['3d']
  const openWon = async (extra: Replies = {}) => {
    const made = await open('3d', extra)
    fireEvent.click(within(panel()).getByRole('button', { name: 'RFQs' }))
    const box = await popup()
    choose(box, 'Won 60')
    return { ...made, box }
  }

  it('"Show more" and scrolling near the end read the next 25, to the last; Back brings the rows and the scroll place', async () => {
    const { fetch, box } = await openWon({ [connectionsUrl(WON[40].id)]: { body: answer(WON[40], [['SHIPPED_IN', 'Shipments', [SHIP]]]) } })
    fireEvent.click(await within(box).findByRole('button', { name: 'Show all 60' }))
    await waitFor(async () => expect([await rows(), order(box), buttons(box)]).toEqual([25, 'By amount', []]))
    fireEvent.click(await within(box).findByRole('button', { name: 'Show more' }))
    await waitFor(async () => expect(await rows()).toBe(50))
    const area = box.querySelector('[data-list-rows]') as HTMLElement
    Object.defineProperties(area, { scrollHeight: { value: 3000, configurable: true }, clientHeight: { value: 500, configurable: true } })
    area.scrollTop = 2400
    fireEvent.scroll(area)
    await waitFor(async () => expect(await rows()).toBe(60))
    expect(within(box).queryByRole('button', { name: 'Show more' })).toBeNull()
    area.scrollTop = 1200
    fireEvent.scroll(area)
    const calls = fetch.mock.calls.length
    fireEvent.click(within(box).getByRole('button', { name: /^RFQ-140/ }))
    await waitFor(() => expect(view.cards()[0]).toBe(WON[40].id))
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    const again = await popup()
    expect(within(again).getAllByRole('listitem')).toHaveLength(60)
    expect((again.querySelector('[data-list-rows]') as HTMLElement).scrollTop).toBe(1200)
    expect(fetch.mock.calls.length).toBe(calls + 2)               // (only the RFQ was read: related, and quietly whole)
  })

  it('never a record of another list, and a text with no match says so', async () => {
    const { box } = await openWon({ [listUrl('won', { q: 'rfq' })]: page([...WON.slice(0, 2), ...LOST], 5) })
    const search = within(box).getByRole('searchbox')
    fireEvent.change(search, { target: { value: 'rfq' } })
    await waitFor(async () => expect(await rows()).toBe(2))
    fireEvent.change(search, { target: { value: 'zzz' } })
    expect(await within(box).findByText('Nothing found for "zzz" in this list.')).toBeInTheDocument()
    fireEvent.change(search, { target: { value: '' } })
    await waitFor(async () => expect(await rows()).toBe(5))
    expect(order(box)).toBe('Top 5 by amount')
  })

  it('a search shows all its matches; cleared, also after Back: the rows as they were before it', async () => {
    const { box } = await openWon({ [connectionsUrl(WON[31].id)]: { body: answer(WON[31], [['SHIPPED_IN', 'Shipments', [SHIP]]]) } })
    fireEvent.click(await within(box).findByRole('button', { name: 'Show 10 more' }))
    fireEvent.change(within(box).getByRole('searchbox'), { target: { value: '13' } })
    await waitFor(() => expect(box).toHaveTextContent('10 of 60 found'))
    expect([await rows(), buttons(box)]).toEqual([10, []])
    fireEvent.click(within(box).getByRole('button', { name: /^RFQ-131/ }))
    await waitFor(() => expect(view.cards()[0]).toBe(WON[31].id))
    act(() => window.history.back())
    const again = await popup()
    expect(within(again).getAllByRole('listitem')).toHaveLength(10)
    fireEvent.change(within(again).getByRole('searchbox'), { target: { value: '' } })
    await waitFor(() => expect(within(again).getAllByRole('listitem')).toHaveLength(15))
    expect(buttons(again)).toEqual(['Show 10 more', 'Show all 60'])
  })

  it('it is as high as its rows; "Show all": its full height; a press of Enter held down picks nothing', async () => {
    const high = vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (this: HTMLElement) {
      return this.matches('[data-list-rows] > div') ? this.querySelectorAll('li').length * 60 : 0
    })
    const { box } = await openWon()
    await within(box).findByRole('button', { name: 'Show all 60' })
    const five = parseFloat(box.style.height)
    expect(five).toBeLessThan(400)
    more(box)
    expect(parseFloat(box.style.height)).toBeGreaterThan(five)
    more(box, 'Show all 60')
    await waitFor(() => expect(box.style.height).toBe('720px'))
    expect(fireEvent.keyDown(within(box).getByRole('button', { name: /^RFQ-100/ }), { key: 'Enter', repeat: true })).toBe(false)
    high.mockRestore()
  })

  it('10 more that cannot be read: its words; Try again brings them', async () => {
    let tries = 0
    const { box } = await openWon({ [listUrl('won', { offset: 25 })]: () => (++tries === 1 ? { status: 503, body: { detail: 'Not now.' } } : page(WON.slice(25, 50), 60)) })
    await within(box).findByRole('button', { name: 'Show 10 more' })
    more(box)
    more(box)
    more(box)
    fireEvent.click(within(await within(box).findByRole('alert')).getByRole('button', { name: 'Try again' }))
    await waitFor(async () => expect(await rows()).toBe(35))
    expect(within(box).queryByRole('alert')).toBeNull()
  })

  it('a list that cannot be read: its words and Try again; a record that cannot be read: the popup stays', async () => {
    let tries = 0
    const { box } = await openWon({
      [listUrl('won')]: () => (++tries === 1 ? { status: 503, body: { detail: 'Not now.' } } : page(WON.slice(0, 25), 60)),
      [connectionsUrl(WON[0].id)]: { status: 503, body: { detail: 'No answer.' } },
    })
    const alert = await within(box).findByRole('alert')
    expect(alert).toHaveTextContent('Not now.')
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    fireEvent.click(await within(box).findByRole('button', { name: /^RFQ-100/ }))
    expect(await within(box).findByText('No answer.')).toBeInTheDocument()
    expect(view.cards()[0]).toBe(SAKURA.id)
  })

  it('X, Escape and a click outside close it and leave the picture; the focus goes back to the list', async () => {
    await open('3d')
    const before = view.cards()
    const ways = [
      async () => { fireEvent.click(within(await popup()).getByRole('button', { name: 'Close' })) },
      async () => { fireEvent.keyDown(document.activeElement!, { key: 'Escape' }) },
      async () => { await quiet(); fireEvent.click(document.querySelector('[data-list-shade]')!) },
    ]
    for (const way of ways) {
      const row = within(panel()).getByRole('button', { name: 'RFQs' })
      row.focus()
      fireEvent.click(row)
      await within(await popup()).findByRole('button', { name: /^RFQ-100/ })
      await way()
      await closed()
      expect([view.cards(), graphs.length, address()]).toEqual([before, 1, [SAKURA.id]])
      await waitFor(() => expect(within(panel()).getByRole('button', { name: 'RFQs' })).toHaveFocus())
    }
  })

  it('it grows out of the place that was clicked; opened again by Back: only a fade', async () => {
    await open('3d', { [connectionsUrl(WON[0].id)]: { body: answer(WON[0], [['SHIPPED_IN', 'Shipments', [SHIP]]]) } })
    const row = within(panel()).getByRole('button', { name: 'RFQs' })
    fireEvent(row, new MouseEvent('pointerup', { bubbles: true, clientX: 300, clientY: 200 }))
    fireEvent.click(row)
    const box = await popup()                                      // (jsdom has no sizes: its middle is 0, 0)
    expect(['--list-x', '--list-y', '--list-s'].map((name) => box.style.getPropertyValue(name))).toEqual(['300px', '200px', '.2'])
    fireEvent.click(await within(box).findByRole('button', { name: /^RFQ-100/ }))
    expect(box.style.getPropertyValue('--list-s')).toBe('')         // a pick: it fades where it stands
    await waitFor(() => expect(view.cards()[0]).toBe(WON[0].id))
    act(() => window.history.back())
    expect((await popup()).style.getPropertyValue('--list-s')).toBe('')
  })

  it('the rest of a double-click on the list card neither closes the popup nor picks a row', async () => {
    vi.spyOn(Date, 'now').mockReturnValue(1_800_000_000_000)      // (all of it in the same moment, however busy the PC)
    const { box } = await openWon()
    const row = await within(box).findByRole('button', { name: /^RFQ-100/ })
    fireEvent.click(document.querySelector('[data-list-shade]')!)
    fireEvent.click(row, { detail: 2 })
    await quiet(100)
    expect(await popup()).toBeInTheDocument()
    expect(address()).toEqual([SAKURA.id])
  })

  it('the arrow keys go from the search box into the rows and back', async () => {
    const { box } = await openWon()
    const first = await within(box).findByRole('button', { name: /^RFQ-100/ })
    fireEvent.keyDown(document.activeElement!, { key: 'ArrowDown' })
    expect(first).toHaveFocus()
    fireEvent.keyDown(first, { key: 'ArrowDown' })
    expect(within(box).getByRole('button', { name: /^RFQ-101/ })).toHaveFocus()
    fireEvent.keyDown(document.activeElement!, { key: 'ArrowUp' })
    fireEvent.keyDown(document.activeElement!, { key: 'ArrowUp' })
    expect(within(box).getByRole('searchbox')).toHaveFocus()
  })

  it('in full screen it is drawn inside the full screen; Escape closes the popup only', async () => {
    await open('3d')
    fireEvent.click(screen.getByRole('button', { name: /full screen/i }))
    const outside = document.querySelector('.graph3d')!.closest('.fixed') as HTMLElement
    fireEvent.click(within(panel()).getByRole('button', { name: 'RFQs' }))
    expect(outside).toContainElement(await popup())
    await within(await popup()).findByRole('button', { name: /^RFQ-100/ })
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    await closed()
    expect(document.querySelector('.graph3d')!.closest('.fixed')).toBe(outside)
  })
})

describe('what the first rows are', () => {
  const cards = (type: GraphNode['type'], amounts: (number | null)[]) => amounts.map((amount, i) => {
    const own = node(type, String(i), `Card ${i}`)
    const edge = { id: `e${i}`, source: 'a', target: own.id, type: 'X', amount }
    return { own, node: own, edge, drawn: edge } as unknown as AcrossCard
  })

  it('by amount only with amounts in that order; the latest of the records with a day; nothing claimed of the others', () => {
    for (const type of ['rfq', 'product', 'customer', 'sales_person', 'state', 'sale_type'] as const) {
      expect([false, true].map((whole) => orderWords(type, cards(type, [9, 5, 5, null]), 1200, whole))).toEqual(['Top 4 by amount', 'By amount'])
      expect(orderWords(type, cards(type, [5, 9]), 20, false)).toBe('2 of 20')
      expect(orderWords(type, cards(type, [null, null]), 1200, false)).toBe('2 of 1,200')
    }
    for (const type of ['shipment', 'plan', 'ticket', 'claim', 'visit'] as const) {
      expect([false, true].map((whole) => orderWords(type, cards(type, [null, 7]), 20, whole))).toEqual(['Latest 2', 'Latest first'])
    }
    for (const type of ['serial', 'item', 'supplier', 'document'] as const) {
      expect([false, true].map((whole) => orderWords(type, cards(type, [3, 2]), 21, whole))).toEqual(['2 of 21', ''])
    }
    expect(orderWords('rfq', cards('rfq', [1]), 1, true)).toBe('')
  })
})

describe('the cards are locked in place', () => {
  it('3D: no card can be dragged; a press that moves 1-3 px never reaches the library, a real drag does', async () => {
    await open('3d')
    const graph = lastGraph()
    expect(graph.props.enableNodeDrag).toBe(false)
    const moves = vi.fn()
    graph.canvas.addEventListener('pointermove', moves)
    const send = (type: string, x: number, buttons = 1) => fireEvent(graph.canvas, Object.assign(new MouseEvent(type, { bubbles: true, clientX: x, clientY: 50, buttons }), { pointerId: 1 }))
    send('pointerdown', 100)
    send('pointermove', 101)
    send('pointermove', 103)
    send('pointerup', 103, 0)
    expect(moves).not.toHaveBeenCalled()
    send('pointermove', 104, 0)                                   // no button pressed: only the mouse passing
    send('pointerdown', 100)
    send('pointermove', 108)
    send('pointermove', 102)                                      // turning now: every move counts, also back near the start
    expect(moves).toHaveBeenCalledTimes(3)
  })

  it('2D: the cards stay, the picture can be moved', async () => {
    await open('2d')
    expect(lastChart().option!.series[0]).toMatchObject({ draggable: false, roam: true })
  })
})
