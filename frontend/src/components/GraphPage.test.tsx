// Knowledge graph: a search hit draws its tree (ECharts is a fake - jsdom has no canvas - so the tests check the
// option it gets), a click fills the side panel, a double-click goes into a card and a double-click on the top card
// goes back, Similar customers, the FY filter asks again, Reset, the 150-node cap, the option itself (09-Dec: the
// tree - the top card in its own type's colour, the bands in their order, "+N more" / "See all", the org-chart
// lines), the zoom buttons, Browse (the start page, a list, its filter and "Show more", "See all"), friendly errors.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { readColours } from '../charts/chartOption'
import { cardRect, overlaps } from '../charts/graphLayout'
import {
  BAND_LIMIT, BAND_LIMIT_NARROW, MAX_SIZE, MIN_SCALE, MIN_SIZE, bandsOf, buildGraphOption, edgeWidth, nodeSize, planTree,
} from '../charts/graphOption'
import { TYPE_ICONS } from '../charts/graphLook'
import { parseRoute } from '../router'
import { charts, lastChart } from '../test/fakeEcharts'
import { type Replies, callsTo, fakeFetch as fakeFetchOnly } from '../test/fakeFetch'
import { pathUrl, withPaths } from '../test/graphPaths'
import { ASHA, renderAt } from '../test/render'
import type { GraphEdge, GraphExplainReply, GraphNode, GraphNodeReply, GraphSimilarReply } from '../types'
import GraphPage, { AT_MAX, EXPLAIN_FAILED, MAX_HITS, SEARCH_HINT } from './GraphPage'
import { EMPTY_GRAPH, TYPE_COLOURS, TYPE_ORDER, mergeGraph } from './graphData'

// 10-Dec: every tree is a path (GET /api/graph/path): each one-node reply is served as its one-step path too
const fakeFetch = (replies: Replies) => fakeFetchOnly(withPaths(replies))

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))

afterEach(() => { charts.length = 0 })

function node(type: GraphNode['type'], key: string, label: string, amount: number | null, extra: Partial<GraphNode> = {}): GraphNode {
  const names = { customer: 'Customer', product: 'Product', category: 'Category', sales_person: 'Sales person',
    state: 'State / country', sale_type: 'Sale type', document: 'Document' }
  return { id: `${type}:${key}`, type, type_name: names[type], key, label, sub: '', amount,
    amount_text: amount === null ? '' : amount.toLocaleString('en-IN', { minimumFractionDigits: 2 }), ...extra }
}

function edge(source: string, target: string, type: string, amount?: number): GraphEdge {
  return { id: `${source}|${type}|${target}`, source, target, type,
    ...(amount === undefined ? {} : { amount, amount_text: amount.toLocaleString('en-IN', { minimumFractionDigits: 2 }) }) }
}

const PERIOD = { fy: '', label: 'All data up to today', from: '21-Dec-2025', to: '04-Nov-2026', so_far: true,
  text: 'All data up to today (21-Dec-2025 to 04-Nov-2026)' }
const PERIOD_2526 = { fy: '2526', label: 'FY 2025-26', from: '01-Apr-2025', to: '31-Mar-2026', so_far: false,
  text: 'FY 2025-26 (01-Apr-2025 to 31-Mar-2026)' }

const AURORA = node('customer', '3680', 'Aurora Hydraulics Private Limited', 29088275, {
  sub: 'Chennai, Tamil Nadu · Local Customer', quantity_text: '812', invoices: 61, invoices_text: '61', data_from: '03-Apr-2026',
  data_to: '02-Nov-2026', ask: 'Top products bought by Aurora Hydraulics Private Limited',
})
const MOTOR = node('product', '45', 'Hydraulic motor HM-346-1B', 9000000, { sub: 'FG00045 · Hydraulic motors' })
const PRIYA = node('sales_person', '4', 'Priya Iyer', 180984185.5)
const TAMIL = node('state', 'Tamil Nadu', 'Tamil Nadu', 468912301.5)

const AURORA_REPLY: GraphNodeReply = {
  node: AURORA, period: PERIOD,
  neighbours: [MOTOR, PRIYA, TAMIL],
  edges: [{ ...edge(AURORA.id, MOTOR.id, 'BOUGHT', 1250000), invoices: 3, invoices_text: '3' }, edge(AURORA.id, PRIYA.id, 'HANDLED_BY', 29000000),
    edge(AURORA.id, TAMIL.id, 'IN_STATE', 29088275)],
  groups: [{ edge: 'BOUGHT', type: 'product', shown: 1, total: 105 }, { edge: 'HANDLED_BY', type: 'sales_person', shown: 1, total: 1 },
    { edge: 'IN_STATE', type: 'state', shown: 1, total: 1 }],
  notes: ['Unknown product (service lines, or items not in the master): 7,125.00 is in the total but not drawn.'],
}
const HYDRAULIC = node('category', 'Hydraulic motors', 'Hydraulic motors', 621565971)
const CATALOGUE = node('document', 'product_catalogue.pdf#2', 'Product Catalogue, page 2', null, { sub: 'product_catalogue.pdf' })
const MOTOR_REPLY: GraphNodeReply = {
  node: { ...MOTOR, quantity_text: '10', invoices_text: '3', ask: 'Top customers of Hydraulic motor HM-346-1B' }, period: PERIOD,
  neighbours: [AURORA, HYDRAULIC, CATALOGUE],
  edges: [edge(AURORA.id, MOTOR.id, 'BOUGHT', 1250000), edge(MOTOR.id, HYDRAULIC.id, 'IN_CATEGORY', 9000000),
    { ...edge(MOTOR.id, CATALOGUE.id, 'COVERED_BY'), mentions: 8, through: 'Hydraulic motors' }],
  groups: [{ edge: 'BOUGHT', type: 'customer', shown: 1, total: 1 }, { edge: 'IN_CATEGORY', type: 'category', shown: 1, total: 1 },
    { edge: 'COVERED_BY', type: 'document', shown: 1, total: 1 }],
  notes: [],
}
const SIMILAR: GraphSimilarReply = {
  customer: AURORA, period: PERIOD, products: 105,
  similar: [node('customer', '12', 'Twin Buyer Ltd', 900, { shared_products: 40, score_text: '38%' })],
  edges: [{ ...edge(AURORA.id, 'customer:12', 'BUYS_LIKE'), shared_products: 40, score_text: '38%' }],
}
const TYPES = { period: PERIOD, types: [
  { type: 'customer', name: 'Customers', count: 4982, sales: 3280000000, sales_text: 'INR 328 Cr' },
  { type: 'product', name: 'Products', count: 1290, sales: 3270000000, sales_text: 'INR 327 Cr' },
  { type: 'category', name: 'Categories', count: 41, sales: 3270000000, sales_text: 'INR 327 Cr' },
  { type: 'sales_person', name: 'Sales people', count: 18, sales: 3280000000, sales_text: 'INR 328 Cr' },
  { type: 'state', name: 'States / countries', count: 33, sales: 3280000000, sales_text: 'INR 328 Cr' },
  { type: 'sale_type', name: 'Sale types', count: 3, sales: 3280000000, sales_text: 'INR 328 Cr' },
] }

const SEARCH_URL = '/api/graph/search?q=Aurora'
const AURORA_URL = '/api/graph/node?type=customer&id=3680&limit=25'
const MOTOR_URL = '/api/graph/node?type=product&id=45&limit=25'

function replies(extra = {}) {
  return {
    [SEARCH_URL]: { body: { q: 'Aurora', results: [AURORA, node('customer', '32', 'Aurora Fluid Power Limited', null)] } },
    [AURORA_URL]: { body: AURORA_REPLY },
    [MOTOR_URL]: { body: MOTOR_REPLY },
    // going into the motor from Aurora (the tests of going in and back: the motor's own links stand for its tree)
    [pathUrl([AURORA.id, MOTOR.id])]: { body: MOTOR_REPLY },
    '/api/graph/similar?customer_id=3680': { body: SIMILAR },
    '/api/graph/types': { body: TYPES },
    ...extra,
  }
}

/** Types Aurora, picks the hit and waits for the graph. */
async function drawAurora() {
  fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'Aurora' } })
  fireEvent.click(await screen.findByRole('option', { name: /Aurora Hydraulics Private Limited/ }))
  await waitFor(() => expect(lastChart()?.types()).toEqual(['graph']))
  return lastChart()
}

const handler = (name: string) => lastChart().on.mock.calls.find(([event]) => event === name)![1] as (p: unknown) => void
const seriesData = () => lastChart().option!.series[0].data as { id: string; x: number; y: number; symbol: string; symbolSize: number[] }[]
// the cards of the graph's nodes (not the lines' joints, the captions or the "+N more" / "See all" cards), top first
const nodeIds = () => seriesData().map((n) => n.id).filter((id) => !/^(j|cap|more|less|all):/.test(id))
const extraIds = () => seriesData().map((n) => n.id).filter((id) => /^(more|less|all):/.test(id))
// a card's picture as SVG text
const svg = (symbol: string) => decodeURIComponent(symbol.slice(symbol.indexOf(',') + 1))
const cardOf = (id: string) => svg(seriesData().find((n) => n.id === id)!.symbol)
const click = (id: string) => handler('click')({ dataType: 'node', data: { id } })
const dblclick = (id: string) => handler('dblclick')({ dataType: 'node', data: { id } })

describe('GraphPage', () => {
  it('opens at /graph from the menu of every user, on the Browse start page', async () => {
    expect(parseRoute('/graph')).toEqual({ kind: 'graph' })
    fakeFetch({ '/api/me': { body: ASHA }, '/api/graph/types': { body: TYPES } })
    window.history.pushState(null, '', '/graph')
    render(<App />)
    const link = await screen.findByRole('link', { name: 'Knowledge graph' }, { timeout: 4000 }) // the whole app loads first
    expect(link).toHaveAttribute('aria-current', 'page')
    await waitFor(() => expect(document.title).toBe('Knowledge graph · SS Manufacturing'))
    expect(screen.getByText('Browse the data')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: /Customers/ })).toBeInTheDocument()
  })

  it('draws the tree of a search hit with the details in the panel', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/graph', <GraphPage />)

    fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'A' } })  // 1 letter: no search yet
    const chart = await drawAurora()
    expect(fetch.mock.calls.some(([url]) => String(url).includes('q=A&') || String(url).endsWith('q=A'))).toBe(false)

    const series = chart.option!.series[0]
    expect(series.layout).toBe('none')                                           // the tree's own places: nothing wobbles
    expect(nodeIds()).toEqual(['customer:3680', 'product:45', 'sales_person:4', 'state:Tamil Nadu'])
    const [top, ...cards] = seriesData()
    expect(top.id).toBe(AURORA.id)                                               // Aurora at the top ...
    for (const card of cards) expect(card.y, card.id).toBeGreaterThan(top.y)     // ... everything under it
    // the top card: its name, its type and place, its numbers
    expect(cardOf(AURORA.id)).toContain('Aurora Hydraulics')                    // (on two lines when long)
    expect(cardOf(AURORA.id)).toContain('Limited')
    expect(cardOf(AURORA.id)).toContain('Customer · Chennai, Tamil Nadu')
    expect(cardOf(AURORA.id)).toContain('INR 2.9 Cr · 61 invoices')
    // a card under it: what Aurora bought of the motor (the link's numbers)
    expect(cardOf(MOTOR.id)).toContain('Hydraulic motor')
    expect(cardOf(MOTOR.id)).toContain('HM-346-1B')
    expect(cardOf(MOTOR.id)).toContain('INR 12.5 L · 3 invoices')
    // a caption per band, with how many there are in all (105 products: the node reply's groups)
    expect(seriesData().filter((n) => n.id.startsWith('cap:')).map((n) => (n as unknown as { name: string }).name))
      .toEqual(['Products · 105', 'Sales people · 1', 'States / countries · 1'])
    expect(chart.option!.legend[0].data).toEqual(['Customer', 'Product', 'Sales person', 'State / country'])
    expect(screen.getByRole('img', { name: /Knowledge graph around Aurora Hydraulics Private Limited: 4 nodes/ })).toBeInTheDocument()

    const panel = screen.getByRole('complementary', { name: 'Node details' })
    expect(within(panel).getByText('INR 2,90,88,275.00')).toBeInTheDocument()
    expect(within(panel).getByText('All data up to today (21-Dec-2025 to 04-Nov-2026)')).toBeInTheDocument()
    expect(within(panel).getByText(/Unknown product .* is in the total but not drawn/)).toBeInTheDocument()
    expect(within(panel).getByText('Bought · products (top 1 of 105)')).toBeInTheDocument()
    expect(within(panel).getByRole('link', { name: 'Ask about this' }))
      .toHaveAttribute('href', `/new?q=${encodeURIComponent('Top products bought by Aurora Hydraulics Private Limited')}`)
    expect(within(panel).getByRole('button', { name: 'At the top' })).toBeDisabled()
  })

  it('shows a clicked card in the panel and marks it, the tree staying as it is', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    const places = seriesData().map((n) => [n.id, n.x, n.y])
    expect(cardOf(MOTOR.id)).not.toContain('stroke-width="2"')

    click('product:45')

    const panel = screen.getByRole('complementary', { name: 'Node details' })
    expect(await within(panel).findByText('INR 90,00,000.00')).toBeInTheDocument()
    expect(within(panel).getByText('Hydraulic motor HM-346-1B')).toBeInTheDocument()
    expect(within(panel).getByText('8 mentions')).toBeInTheDocument()          // the PDF page that covers it
    expect(within(panel).getByRole('button', { name: 'Open' })).toBeEnabled()
    await waitFor(() => expect(cardOf(MOTOR.id)).toContain(`stroke="${TYPE_COLOURS.product}" stroke-width="2"`)) // marked in its green
    expect(seriesData().map((n) => [n.id, n.x, n.y])).toEqual(places)           // the tree stays as it is
    handler('click')({ dataType: 'edge', data: {} })                            // a line: nothing happens
    click('j:top')                                                              // a joint of the lines: nothing
    click('cap:product')                                                        // a caption: nothing
    expect(within(panel).getByText('Hydraulic motor HM-346-1B')).toBeInTheDocument()
  })

  it('goes into a double-clicked card: it is the top card with only its own links, the path grows', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    dblclick('product:45')

    // a product's bands: its category, its customers, its documents
    await waitFor(() => expect(nodeIds()).toEqual(['product:45', 'category:Hydraulic motors', 'customer:3680',
      'document:product_catalogue.pdf#2']))                                    // Aurora's other links are gone
    const links = lastChart().option!.series[0].links as { edgeId?: string; lineStyle: { type?: string } }[]
    expect(links.filter((l) => l.edgeId)).toHaveLength(3)                        // a drop for each link
    expect(links.find((l) => l.edgeId?.includes('COVERED_BY'))!.lineStyle.type).toBe('dashed')
    expect(screen.getByText('Hydraulic motor HM-346-1B · All data up to today')).toBeInTheDocument()
    const path = screen.getByRole('navigation', { name: 'Path' })
    expect(within(path).getByRole('button', { name: 'Aurora Hydraulics Private Limited' })).toBeInTheDocument()
    expect(within(path).getByText(/^Double-click a card to go inside - the next row shows only what matches the whole path.* · Double-click the top card to go back$/))
      .toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'At the top' })).toBeDisabled()
  })

  it('adds the similar customers of a customer, in a band of their own', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    fireEvent.click(screen.getByRole('button', { name: 'Similar customers' }))

    expect(await screen.findByText('Twin Buyer Ltd')).toBeInTheDocument()
    expect(screen.getByText('40 shared · 38%')).toBeInTheDocument()
    await waitFor(() => expect(nodeIds()).toContain('customer:12'))
    const links = lastChart().option!.series[0].links as { edgeId: string }[]
    expect(links.some((l) => l.edgeId === 'customer:3680|BUYS_LIKE|customer:12')).toBe(true)
    expect(seriesData().some((n) => n.id === 'cap:similar')).toBe(true)
    expect(cardOf('customer:12')).toContain('40 shared · 38%')
  })

  it('asks again for the drawn nodes when the FY changes', async () => {
    const fetch = fakeFetch(replies({
      '/api/graph/node?type=customer&id=3680&fy=2526&limit=25': { body: { ...AURORA_REPLY, period: PERIOD_2526,
        node: { ...AURORA, amount: 5000, amount_text: '5,000.00' }, neighbours: [MOTOR], edges: [AURORA_REPLY.edges[0]] } },
    }))
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    fireEvent.change(screen.getByLabelText('Period'), { target: { value: '2526' } })

    expect(await screen.findByText('INR 5,000.00')).toBeInTheDocument()
    expect(fetch.mock.calls.map(([url]) => url)).toContain(pathUrl([AURORA.id], '2526'))   // the same path, that year
    expect(nodeIds()).toEqual(['customer:3680', 'product:45'])
    expect(screen.getByText('01-Apr-2025 to 31-Mar-2026')).toBeInTheDocument()
  })

  it('starts again with Reset (on the Browse start page)', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))

    expect(screen.getByText('Browse the data')).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /Knowledge graph around/ })).not.toBeInTheDocument()
  })

  it('says clearly when the search or the graph cannot be read', async () => {
    fakeFetch(replies({
      '/api/graph/search?q=zz': { body: { q: 'zz', results: [] } },
      '/api/graph/search?q=%27x': { status: 400, body: { detail: 'Type at least 2 characters to search.' } },
      [AURORA_URL]: { status: 503, body: { detail: 'The SS Manufacturing data (MySQL) cannot be read right now - please try again in a minute.' } },
    }))
    renderAt('/graph', <GraphPage />)
    const box = screen.getByRole('combobox', { name: 'Search' })

    fireEvent.change(box, { target: { value: 'zz' } })
    expect(await screen.findByText('Nothing found for "zz".')).toBeInTheDocument()
    fireEvent.change(box, { target: { value: "'x" } })
    expect(await screen.findByText('Type at least 2 characters to search.')).toBeInTheDocument()

    fireEvent.change(box, { target: { value: 'Aurora' } })
    fireEvent.click(await screen.findByRole('option', { name: /Aurora Hydraulics Private Limited/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The SS Manufacturing data (MySQL) cannot be read right now')
    expect(screen.queryByRole('img', { name: /Knowledge graph around/ })).not.toBeInTheDocument()
  })

  it('picks a hit with the arrow keys and Enter', async () => {
    fakeFetch(replies({ '/api/graph/node?type=customer&id=32&limit=25': { body: { ...AURORA_REPLY,
      node: node('customer', '32', 'Aurora Fluid Power Limited', 2691000), neighbours: [], edges: [], groups: [], notes: [] } } }))
    renderAt('/graph', <GraphPage />)
    const box = screen.getByRole('combobox', { name: 'Search' })
    fireEvent.change(box, { target: { value: 'Aurora' } })
    await screen.findByRole('option', { name: /Aurora Fluid Power/ })

    fireEvent.keyDown(box, { key: 'ArrowDown' })
    fireEvent.keyDown(box, { key: 'Enter' })

    await waitFor(() => expect(nodeIds()).toEqual(['customer:32']))
  })
})

describe('the graph data and option', () => {
  it('merges without duplicates and stops at the node cap', () => {
    const many = Array.from({ length: 10 }, (_, i) => node('product', String(i), `P${i}`, i))
    const first = mergeGraph(EMPTY_GRAPH, [AURORA, ...many.slice(0, 5)], many.slice(0, 5).map((p) => edge(AURORA.id, p.id, 'BOUGHT', 1)), 8)
    expect(first.left).toBe(0)
    const second = mergeGraph(first.graph, many, many.map((p) => edge(AURORA.id, p.id, 'BOUGHT', 1)), 8)
    expect(second.graph.nodes).toHaveLength(8)
    expect(second.left).toBe(3)
    expect(second.graph.edges).toHaveLength(7)                                  // only edges whose two ends are drawn
    const again = mergeGraph(second.graph, [{ ...AURORA, amount: null, amount_text: '' }], [])
    expect(again.graph.nodes[0].amount).toBe(29088275)                          // a copy without numbers keeps them
  })

  it('sizes the 3D balls by net sales and edges by amount; the tooltips give the full name and the numbers', () => {
    expect(nodeSize(AURORA, 29088275, 1000)).toBe(MAX_SIZE)
    expect(nodeSize(node('customer', '1', 'Small', 1000), 29088275, 1000)).toBe(MIN_SIZE)
    const middle = nodeSize(MOTOR, 1e10, 1e6)                                  // 10 lakh .. 1,000 crore: in between
    expect(middle).toBeGreaterThan(MIN_SIZE)
    expect(middle).toBeLessThan(MAX_SIZE)
    expect(nodeSize(node('customer', '1', 'Credit only', -500), 100)).toBe(MIN_SIZE)
    expect(nodeSize(CATALOGUE, 100)).toBeLessThan(MAX_SIZE)
    expect(edgeWidth(edge('a', 'b', 'BOUGHT', 100), 100)).toBe(8)
    expect(edgeWidth({ ...edge('a', 'b', 'COVERED_BY'), mentions: 3 }, 100)).toBe(1.2)

    const withEdge = buildGraphOption({ nodes: [AURORA, MOTOR], edges: [edge(AURORA.id, MOTOR.id, 'BOUGHT', 1250000)] },
      readColours(), { center: AURORA.id }) as any
    const tip = withEdge.tooltip.formatter({ dataType: 'edge', data: { edgeId: `${AURORA.id}|BOUGHT|${MOTOR.id}` } })
    expect(tip).toContain('Aurora Hydraulics Private Limited → Hydraulic motor HM-346-1B')
    expect(tip).toContain('12,50,000.00')
    const card = withEdge.tooltip.formatter({ dataType: 'node', data: { id: MOTOR.id } })
    expect(card).toContain('Hydraulic motor HM-346-1B')                         // the full name ...
    expect(card).toContain('90,00,000.00')                                      // ... its own net sales ...
    expect(card).toContain('Bought · Aurora Hydraulics Private')                // ... and its link's
    expect(card).toContain('12,50,000.00')
  })
})

describe('the 2D tree (09-Dec: "top to bottom, cards, one colour per type")', () => {
  // Aurora (or another top node) with these nodes under it, each linked to the top node
  const tree = (top: GraphNode, under: GraphNode[], kind = (n: GraphNode) => (n.type === 'document' ? 'COVERED_BY' : 'BOUGHT')) =>
    ({ nodes: [top, ...under], edges: under.map((n, i) => edge(top.id, n.id, kind(n), kind(n) === 'COVERED_BY' ? undefined : 1000000 / (i + 1))) })
  const products = (count: number) => Array.from({ length: count }, (_, i) =>
    node('product', String(i), `Hydraulic motor HM-${300 + i}-1B`, 9000000 / (i + 1), { sub: `FG${i}` }))
  const build = (data: ReturnType<typeof tree>, view = {}) =>
    buildGraphOption(data, readColours(), { center: data.nodes[0].id, width: 1100, height: 700, ...view }) as any
  const ids = (option: any) => (option.series[0].data as { id: string }[]).map((n) => n.id)
  const captions = (option: any) => (option.series[0].data as { id: string; name: string }[]).filter((n) => n.id.startsWith('cap:')).map((n) => n.name)

  it('the top card keeps ITS OWN type colour (a product is green, never the brand blue), with a thick border and a ring', () => {
    const option = build(tree(MOTOR, [AURORA, HYDRAULIC]))
    const [top, ...rest] = option.series[0].data
    const picture = svg(top.symbol)
    expect(top.id).toBe(MOTOR.id)
    expect(picture).toContain(`stroke="${TYPE_COLOURS.product}" stroke-width="2"`)    // its border, in green
    expect(picture).toContain('stroke-opacity')                                        // the soft ring around it
    expect(picture).toContain(`fill="${TYPE_COLOURS.product}"`)                       // its icon tile
    expect(picture).toContain(TYPE_ICONS.product)
    for (const brand of [readColours('light').series[0], readColours('dark').series[0]]) expect(picture).not.toContain(brand)
    expect(top.symbolSize[0]).toBeGreaterThan(rest[0].symbolSize[0])                  // bigger than the others
    expect(top.symbolSize[1]).toBeGreaterThan(rest[0].symbolSize[1])
    const aurora = svg(rest.find((n: any) => n.id === AURORA.id).symbol)
    expect(aurora).toContain(`fill="${TYPE_COLOURS.customer}"`)                       // a customer card: blue
    expect(aurora).not.toContain('stroke-width="2"')                                  // not marked
  })

  it('one colour per type, never reused; the legend shows only the types on the screen and cannot hide them', () => {
    const colours = TYPE_ORDER.map((type) => TYPE_COLOURS[type])
    expect(new Set(colours).size).toBe(TYPE_ORDER.length)
    expect(TYPE_COLOURS).toEqual({ customer: '#2563EB', product: '#16A34A', category: '#F97316', sales_person: '#7C3AED',
      state: '#0D9488', sale_type: '#DB2777', document: '#64748B' })
    const option = build(tree(MOTOR, [AURORA, HYDRAULIC, CATALOGUE]))
    expect(option.legend[0].data).toEqual(['Customer', 'Product', 'Category', 'Document'])
    expect(option.legend[0].selectedMode).toBe(false)
    expect(option.series[0].categories.map((c: any) => c.itemStyle.color)).toEqual(colours)
  })

  it('a card: a strip and an icon tile in its type colour, its name cut with … (the full name in the tooltip) and a fact line', () => {
    const long = node('product', '9', 'Gear pump GP-2200 series with a very long description for the card', 4500000)
    const option = build(tree(AURORA, [long, CATALOGUE]))
    const picture = svg(option.series[0].data.find((n: any) => n.id === long.id).symbol)
    expect(picture).toContain('Gear pump')                                            // on two lines ...
    expect(picture).toContain('GP-2200')
    expect(picture).toContain('…')                                                    // ... cut at the end
    expect(picture).not.toContain('for the card')
    expect(picture).toContain('INR 10 L')                                             // its link's amount
    expect(option.tooltip.formatter({ dataType: 'node', data: { id: long.id } })).toContain('for the card')
    const page = svg(option.series[0].data.find((n: any) => n.id === CATALOGUE.id).symbol)
    expect(page).toContain(`fill="${TYPE_COLOURS.document}"`)
    expect(page).toContain('product_catalogue.pdf')                                   // no amount: its file
    const odd = node('product', '8', 'Pumps & <motors>', 100)                          // the SVG stays well-formed
    expect(svg(build(tree(AURORA, [odd])).series[0].data[1].symbol)).toContain('Pumps &amp; &lt;motors&gt;')
  })

  it.each([
    ['customer', AURORA, [CATALOGUE, node('sale_type', 'Domestic', 'Domestic', 5), TAMIL, PRIYA, MOTOR],
      ['Products · 1', 'Sales people · 1', 'States / countries · 1', 'Sale types · 1', 'Document pages · 1']],
    ['product', MOTOR, [CATALOGUE, AURORA, HYDRAULIC], ['Categories · 1', 'Customers · 1', 'Document pages · 1']],
    ['category', HYDRAULIC, [CATALOGUE, MOTOR], ['Products · 1', 'Document pages · 1']],
    ['sales person', PRIYA, [AURORA], ['Customers · 1']],
  ])('a %s at the top: its bands in their fixed order, each with a caption', (_, top, under, expected) => {
    const option = build(tree(top as GraphNode, under as GraphNode[]))
    expect(captions(option)).toEqual(expected)
    // the bands one under the other: each caption under the one before it
    const ys = (option.series[0].data as any[]).filter((n) => n.id.startsWith('cap:')).map((n) => n.y)
    expect(ys).toEqual([...ys].sort((a, b) => a - b))
  })

  it(`a big band: the ${BAND_LIMIT} biggest first, "+N more" and "See all"; opened, all of them and "Show fewer"`, () => {
    const many = products(30).reverse()                                               // the server's order does not matter
    const data = tree(AURORA, many)
    const folded = build(data, { totals: { product: 105 } })
    const shown = ids(folded).filter((id) => id.startsWith('product:'))
    expect(shown).toHaveLength(BAND_LIMIT)
    expect(shown[0]).toBe('product:29')                                               // the biggest link first
    expect(ids(folded).filter((id) => /^(more|less|all):/.test(id))).toEqual(['more:product', 'all:product'])
    expect(svg(folded.series[0].data.find((n: any) => n.id === 'more:product').symbol)).toContain('+18 more')
    expect(svg(folded.series[0].data.find((n: any) => n.id === 'all:product').symbol)).toContain('See all 105')
    expect(captions(folded)).toEqual(['Products · 105'])
    expect(folded.tooltip.formatter({ dataType: 'node', data: { id: 'all:product' } })).toContain('all 105 products of Aurora')

    const opened = build(data, { totals: { product: 105 }, expanded: ['product'] })
    expect(ids(opened).filter((id) => id.startsWith('product:'))).toHaveLength(30)
    expect(ids(opened).filter((id) => /^(more|less|all):/.test(id))).toEqual(['less:product', 'all:product'])
    // a band of 13: all 13, no "+1 more"; a list the Browse page has no "See all" for (a category's documents)
    expect(ids(build(tree(AURORA, products(13)))).filter((id) => /^(more|less|all):/.test(id))).toEqual([])
    expect(ids(build(tree(HYDRAULIC, Array.from({ length: 20 }, (_, i) => node('document', `p${i}`, `Page ${i}`, null))))))
      .toContain('more:document')
    expect(ids(build(tree(HYDRAULIC, Array.from({ length: 20 }, (_, i) => node('document', `p${i}`, `Page ${i}`, null))))))
      .not.toContain('all:document')
  })

  it('wraps a band onto rows; no card lies on another; it fits the box\'s width', () => {
    for (const [count, width] of [[12, 1100], [30, 1100], [30, 700], [12, 380]] as const) {
      const plan = planTree(tree(AURORA, products(count)), { center: AURORA.id, width, narrow: width < 480, expanded: ['product'] })
      const rects = plan.cards.map((card) => ({ id: card.id, rect: cardRect(card.kind === 'top' ? plan.topCard : plan.card, card.at) }))
      const clash = rects.flatMap((a, i) => rects.slice(i + 1).filter((b) => overlaps(a.rect, b.rect)).map((b) => `${a.id}/${b.id}`))
      expect(clash, `${count} in ${width}`).toEqual([])
      expect(plan.rect[2] - plan.rect[0], `${count} in ${width}`).toBeLessThanOrEqual(width - 24)
      const rows = new Set(plan.cards.filter((card) => card.kind !== 'top').map((card) => card.at[1])).size
      expect(rows, `${count} in ${width}`).toBeGreaterThan(1)
    }
  })

  it('the series is placed so the whole tree is in the box (smaller when it does not fit, not under MIN_SCALE)', () => {
    const small = build(tree(AURORA, products(3))).series[0]
    expect(small.left).toBeGreaterThanOrEqual(12)
    expect(small.top).toBeGreaterThanOrEqual(40)                                      // under the legend
    expect(small.data[0].symbolSize).toEqual([350, 106])                               // at its own size (with its ring)
    const big = build(tree(AURORA, products(30)), { expanded: ['product'], height: 500 }).series[0]
    expect(big.data[0].symbolSize[0]).toBeLessThan(350)                               // drawn smaller ...
    expect(big.data[0].symbolSize[0]).toBeGreaterThanOrEqual(350 * MIN_SCALE - 1)
    expect(big.top + big.height).toBeLessThanOrEqual(500)                             // ... to fit the box
    expect(big.nodeScaleRatio).toBe(1)                                                // the cards zoom with the tree
    expect(big.draggable).toBe(false)
  })

  it(`a phone: narrower cards, two columns, at most ${BAND_LIMIT_NARROW} per band`, () => {
    const option = build(tree(AURORA, products(20)), { narrow: true, width: 360, height: 680 })
    const cards = (option.series[0].data as any[]).filter((n) => n.id.startsWith('product:'))
    expect(cards).toHaveLength(BAND_LIMIT_NARROW)
    expect(new Set(cards.map((n) => n.x)).size).toBe(2)
    expect(option.series[0].left + option.series[0].width).toBeLessThanOrEqual(360)
  })

  it('the lines: an org chart down from the top card; a drop carries its link (dashed for a document)', () => {
    const option = build(tree(AURORA, [MOTOR, CATALOGUE]))
    const links = option.series[0].links as any[]
    expect(links[0].source).toBe(AURORA.id)
    const drops = links.filter((l) => l.edgeId)
    expect(drops.map((l) => l.target).sort()).toEqual([CATALOGUE.id, MOTOR.id].sort())
    expect(drops.find((l) => l.target === CATALOGUE.id).lineStyle.type).toBe('dashed')
    expect(links.filter((l) => !l.edgeId).every((l) => l.tooltip?.show === false)).toBe(true)
    const joints = (option.series[0].data as any[]).filter((n) => n.id.startsWith('j:'))
    expect(joints.every((n) => n.symbolSize === 0 && n.tooltip?.show === false)).toBe(true)
    expect(option.series[0].lineStyle).toMatchObject({ curveness: 0, color: readColours().muted })
  })

  it('bandsOf puts the "buys like" customers in their own band and nodes linked to another card in "other"', () => {
    const twin = SIMILAR.similar[0]
    const far = node('customer', '99', 'Far Away Ltd', 10)
    const data = { nodes: [MOTOR, AURORA, twin, far], edges: [edge(AURORA.id, MOTOR.id, 'BOUGHT', 5),
      edge(AURORA.id, twin.id, 'BUYS_LIKE'), edge(AURORA.id, far.id, 'HANDLED_BY')] }
    expect(bandsOf(data, MOTOR).map((band) => [band.key, band.nodes.map((n) => n.id)]))
      .toEqual([['customer', [AURORA.id]], ['similar', [twin.id]], ['other', [far.id]]])
  })
})

describe('GraphChart zoom buttons (15-Nov): +, - and reset at the top right of the graph box', () => {
  it('Zoom in and Zoom out ask ECharts to zoom around the middle; they are not inside the picture', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    const chart = await drawAurora()
    const picture = screen.getByRole('img', { name: /Knowledge graph around/ })
    const zoomIn = screen.getByRole('button', { name: 'Zoom in' })
    expect(picture.contains(zoomIn)).toBe(false)                                    // role="img" would hide it
    expect(picture.parentElement!.contains(zoomIn)).toBe(true)                      // but in the same box
    chart.dispatchAction.mockClear()

    fireEvent.click(zoomIn)
    expect(chart.dispatchAction).toHaveBeenLastCalledWith(expect.objectContaining({ type: 'graphRoam', seriesIndex: 0, zoom: 1.25 }))
    fireEvent.click(screen.getByRole('button', { name: 'Zoom out' }))
    expect(chart.dispatchAction).toHaveBeenLastCalledWith(expect.objectContaining({ type: 'graphRoam', seriesIndex: 0, zoom: 0.8 }))
  })

  it('Reset the view does what Fit does: a new option at normal zoom, the whole tree framed', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    const chart = await drawAurora()
    Object.assign(chart, { getOption: () => ({ series: [{ zoom: 2, center: [40, 50] }] }) })   // the user zoomed and moved
    const before = chart.option
    const places = seriesData().map((n) => [n.x, n.y])

    fireEvent.click(screen.getByRole('button', { name: 'Reset the view' }))
    const series = chart.option!.series[0]
    expect(chart.option).not.toBe(before)
    expect(series.zoom).toBeUndefined()
    expect(series.center).toBeUndefined()
    expect(seriesData().map((n) => [n.x, n.y])).toEqual(places)
  })

  it('a click marks the card and keeps the zoom and the place', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    const chart = await drawAurora()
    Object.assign(chart, { getOption: () => ({ series: [{ zoom: 1.5, center: [10, 20] }] }) })
    const before = seriesData().map((n) => [n.x, n.y])

    click(PRIYA.id)
    await waitFor(() => expect(cardOf(PRIYA.id)).toContain('stroke-width="2"'))
    const series = chart.option!.series[0]
    expect(series.zoom).toBe(1.5)                                                    // the view stays as the user left it
    expect(series.center).toEqual([10, 20])
    expect(seriesData().map((n) => [n.x, n.y])).toEqual(before)
  })

  it('the box grows with the tree (up to a limit); "+N more" opens a band here and "Show fewer" folds it', async () => {
    const pumps = Array.from({ length: 20 }, (_, i) => node('product', String(100 + i), `Pump ${i}`, 1000 * (i + 1)))
    fakeFetch(replies({ [AURORA_URL]: { body: { ...AURORA_REPLY, neighbours: pumps,
      edges: pumps.map((p) => edge(AURORA.id, p.id, 'BOUGHT', 500 + Number(p.key))), groups: [] } } }))
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    const height = () => Number.parseInt((document.querySelector('.echart') as HTMLElement).style.height, 10)
    expect(nodeIds()).toHaveLength(1 + BAND_LIMIT)
    expect(extraIds()).toEqual(['more:product', 'all:product'])
    const folded = height()

    click('more:product')
    await waitFor(() => expect(nodeIds()).toHaveLength(21))
    expect(extraIds()).toEqual(['less:product'])                                    // all 20 there are: no "See all"
    expect(height()).toBeGreaterThanOrEqual(folded)
    expect(height()).toBeLessThanOrEqual(1000)
    expect(screen.getByRole('complementary', { name: 'Node details' })).toHaveTextContent('Aurora Hydraulics') // the panel stays

    click('less:product')
    await waitFor(() => expect(nodeIds()).toHaveLength(1 + BAND_LIMIT))
    dblclick('more:product')                                                         // a double-click on it goes nowhere
    await new Promise((done) => setTimeout(done, 20))
    expect(screen.getByRole('navigation', { name: 'Path' })).not.toHaveTextContent('more')
  })
})

describe('GraphPage remembers the graph (04-Nov: "if I move to another page it is gone")', () => {
  it('shows the same graph and path after leaving the page and coming back, without asking again', async () => {
    const fetch = fakeFetch(replies())
    const first = renderAt('/graph', <GraphPage />)
    await drawAurora()
    dblclick(MOTOR.id)                                                               // into the motor
    await waitFor(() => expect(nodeIds()).toContain('category:Hydraulic motors'))
    const shown = nodeIds()
    const calls = fetch.mock.calls.length

    first.unmount()                                                                  // to another page ...
    renderAt('/graph', <GraphPage />)                                                // ... and back

    await waitFor(() => expect(lastChart()?.types()).toEqual(['graph']))
    expect(nodeIds()).toEqual(shown)                                                 // the same cards
    const path = screen.getByRole('navigation', { name: 'Path' })
    expect(within(path).getByRole('button', { name: 'Aurora Hydraulics Private Limited' })).toBeInTheDocument()
    const panel = screen.getByRole('complementary', { name: 'Node details' })
    expect(within(panel).getByText(/Hydraulic motor HM-346-1B/)).toBeInTheDocument() // the same panel
    expect(fetch.mock.calls.length).toBe(calls)                                      // nothing asked again
  })

  it('keeps it in this tab after a refresh (sessionStorage), and Reset forgets it', async () => {
    fakeFetch(replies())
    const first = renderAt('/graph', <GraphPage />)
    await drawAurora()
    const kept = JSON.parse(window.sessionStorage.getItem('mi.graphPage.v2')!)
    expect(kept.trail.map((n: GraphNode) => n.id)).toEqual([AURORA.id])
    expect(kept.totals).toEqual({ product: 105, sales_person: 1, state: 1 })

    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    expect(window.sessionStorage.getItem('mi.graphPage.v2')).toBeNull()
    first.unmount()
    renderAt('/graph', <GraphPage />)
    expect(screen.getByText('Browse the data')).toBeInTheDocument()
  })

  it('forgets it when the user signs out, so the next person never sees it', async () => {
    fakeFetch({ ...replies(), '/api/me': { body: ASHA }, '/api/logout': { body: { ok: true } } })
    window.history.pushState(null, '', '/graph')
    render(<App />)
    await screen.findByRole('link', { name: 'Knowledge graph' }, { timeout: 4000 })
    await drawAurora()
    expect(window.sessionStorage.getItem('mi.graphPage.v2')).not.toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))   // the round badge in the top bar
    fireEvent.click(await screen.findByRole('button', { name: /sign out|log out/i }))
    await waitFor(() => expect(window.sessionStorage.getItem('mi.graphPage.v2')).toBeNull())
  })
})

describe('GraphPage goes into a card and back (09-Dec: "double-click the top card to go back")', () => {
  const AURORA_ONLY = ['customer:3680', 'product:45', 'sales_person:4', 'state:Tamil Nadu']
  const MOTOR_ONLY = ['product:45', 'category:Hydraulic motors', 'customer:3680', 'document:product_catalogue.pdf#2']

  async function intoMotor() {
    dblclick(MOTOR.id)
    await waitFor(() => expect(nodeIds()).toEqual(MOTOR_ONLY))
  }

  it('shows Browse and the start in the path, with no Back, before going anywhere', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    const path = screen.getByRole('navigation', { name: 'Path' })
    expect(within(path).getByText('Aurora Hydraulics Private Limited')).toHaveAttribute('aria-current', 'step')
    expect(within(path).getAllByRole('button').map((b) => b.textContent)).toEqual(['Browse', '3D view', '⛶ Full screen', 'Hide details »'])
    expect(within(path).getByText('Double-click a card to go inside - the next row shows only what matches the whole path · State / country is fixed by the customer'))
      .toBeInTheDocument()
  })

  it('a double-click on the top card goes back, without asking the server again', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    await intoMotor()
    const calls = fetch.mock.calls.length

    click(MOTOR.id)                                                                 // the double-click's clicks ...
    click(MOTOR.id)
    dblclick(MOTOR.id)                                                              // ... and the double-click: back
    await waitFor(() => expect(nodeIds()).toEqual(AURORA_ONLY))
    expect(seriesData()[0].id).toBe(AURORA.id)                                       // Aurora at the top again
    const panel = screen.getByRole('complementary', { name: 'Node details' })
    expect(within(panel).getByText('INR 2,90,88,275.00')).toBeInTheDocument()     // Aurora in the panel again
    expect(screen.queryByRole('button', { name: '↩ Back' })).not.toBeInTheDocument()
    expect(fetch.mock.calls.length).toBe(calls)                                     // nothing asked again
  })

  it('a single click on the top card shows its details and does not go back', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    await intoMotor()
    click(AURORA.id)                                                                // another card first
    const panel = screen.getByRole('complementary', { name: 'Node details' })
    expect(await within(panel).findByText('INR 2,90,88,275.00')).toBeInTheDocument()

    click(MOTOR.id)                                                                 // the top card: its details
    expect(await within(panel).findByText('INR 90,00,000.00')).toBeInTheDocument()
    await new Promise((done) => setTimeout(done, 20))
    expect(nodeIds()).toEqual(MOTOR_ONLY)                                           // still in the motor
    expect(within(panel).getByRole('button', { name: 'At the top' })).toBeDisabled()
  })

  it('the rest of a double-click that went back does not go back again or in again', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    await intoMotor()

    dblclick(MOTOR.id)                                                              // back to Aurora
    await waitFor(() => expect(nodeIds()).toEqual(AURORA_ONLY))
    dblclick(MOTOR.id)                                                              // a stray 2nd double-click: ignored
    await new Promise((done) => setTimeout(done, 20))
    expect(nodeIds()).toEqual(AURORA_ONLY)
  })

  it('a click on a card that is not the top one only shows its details', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    await intoMotor()

    click(AURORA.id)
    const panel = screen.getByRole('complementary', { name: 'Node details' })
    expect(await within(panel).findByText('INR 2,90,88,275.00')).toBeInTheDocument()
    expect(nodeIds()).toEqual(MOTOR_ONLY)                                           // still in the motor
    // 10-Dec: Aurora is in the path already - it cannot be a step again, only opened on its own
    expect(within(panel).queryByRole('button', { name: 'Open' })).not.toBeInTheDocument()
    expect(within(panel).getByRole('button', { name: 'Open on its own' })).toBeEnabled()
  })

  it('the path and ↩ Back go back too; Open in the panel goes in', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    const panel = screen.getByRole('complementary', { name: 'Node details' })
    fireEvent.click(within(panel).getByRole('button', { name: /Hydraulic motor HM-346-1B/ }))   // a link in the panel
    fireEvent.click(await within(panel).findByRole('button', { name: 'Open' }))
    await waitFor(() => expect(nodeIds()).toEqual(MOTOR_ONLY))
    const path = screen.getByRole('navigation', { name: 'Path' })
    expect(within(path).getByText('Hydraulic motor HM-346-1B')).toHaveAttribute('aria-current', 'step')

    fireEvent.click(within(path).getByRole('button', { name: 'Aurora Hydraulics Private Limited' }))
    await waitFor(() => expect(nodeIds()).toEqual(AURORA_ONLY))

    const later = Date.now() + 1000                                                 // past the quiet time after Back
    vi.spyOn(Date, 'now').mockReturnValue(later)
    await intoMotor()
    fireEvent.click(screen.getByRole('button', { name: '↩ Back' }))
    await waitFor(() => expect(nodeIds()).toEqual(AURORA_ONLY))
  })

  it('a new search starts a new path', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    await intoMotor()
    await drawAurora()
    await waitFor(() => expect(nodeIds()).toEqual(AURORA_ONLY))
    expect(within(screen.getByRole('navigation', { name: 'Path' })).queryByRole('button', { name: /Aurora|Back/ })).not.toBeInTheDocument()
  })
})

describe('GraphPage "Explain this" (19-Nov): the AI writes a few sentences only on a click', () => {
  const EXPLAIN_URL = '/api/graph/explain'
  const AURORA_TEXT: GraphExplainReply = {
    text: 'Aurora Hydraulics Private Limited bought INR 2.91 Crore up to 04-Nov-2026, mostly hydraulic motors.',
    model: 'openai/gpt-oss-120b', model_label: 'Groq gpt-oss-120b', model_note: '', tokens: 640, cached: false,
    node: 'customer:3680', period: 'All data up to today',
  }
  const MOTOR_TEXT: GraphExplainReply = { ...AURORA_TEXT, text: 'The motor sells about INR 90 lakh.', node: 'product:45',
    model_label: 'Groq gpt-oss-120b (2nd key)', model_note: 'the second Groq key answered', tokens: 410 }

  /** The explain reply of the node the page asked about. */
  function explainReplies(extra = {}) {
    return replies({
      [EXPLAIN_URL]: (init?: RequestInit) => {
        const asked = JSON.parse(String(init?.body)) as { type: string }
        return { body: asked.type === 'product' ? MOTOR_TEXT : AURORA_TEXT }
      },
      ...extra,
    })
  }

  /** Holds the explain replies until the function it gives back is called (to see the wait). */
  function holdExplain(fetch: ReturnType<typeof fakeFetch>) {
    let release!: () => void
    const gate = new Promise<void>((done) => { release = done })
    const inner = fetch.getMockImplementation()!
    fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === EXPLAIN_URL) await gate
      return inner(url, init)
    })
    return () => release()
  }

  const panel = () => screen.getByRole('complementary', { name: 'Node details' })

  it('asks nothing before the click; then shows the wait, and the text with the model', async () => {
    const fetch = fakeFetch(explainReplies())
    const release = holdExplain(fetch)
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    const button = within(panel()).getByRole('button', { name: 'Explain this' })
    expect(callsTo(fetch, EXPLAIN_URL)).toEqual([])                                // never by itself
    expect(within(panel()).queryByRole('region', { name: 'AI explanation' })).not.toBeInTheDocument()

    fireEvent.click(button)

    expect(await within(panel()).findByText('The AI is writing about Aurora Hydraulics Private Limited…')).toBeInTheDocument()
    expect(within(panel()).getByRole('button', { name: 'Explain this' })).toBeDisabled()
    release()
    const card = await within(panel()).findByRole('region', { name: 'AI explanation' })
    expect(within(card).getByText(AURORA_TEXT.text)).toBeInTheDocument()
    expect(within(card).getByText('AI · Groq gpt-oss-120b · 640 tokens')).toBeInTheDocument()
    expect(within(panel()).queryByRole('button', { name: 'Explain this' })).not.toBeInTheDocument()
    expect(within(panel()).queryByText(/The AI is writing/)).not.toBeInTheDocument()
    expect(callsTo(fetch, EXPLAIN_URL)).toEqual([{ type: 'customer', id: '3680', fy: '' }])   // only the node, no numbers
  })

  it("shows the server's friendly error, and the button stays to try again", async () => {
    const busy = 'The AI service is busy right now (rate limit). Please wait a minute and ask again.'
    const fetch = fakeFetch(explainReplies({ [EXPLAIN_URL]: { status: 503, body: { detail: busy } } }))
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    fireEvent.click(within(panel()).getByRole('button', { name: 'Explain this' }))

    expect(await within(panel()).findByRole('alert')).toHaveTextContent(busy)
    expect(within(panel()).getByRole('button', { name: 'Explain this' })).toBeEnabled()
    expect(within(panel()).queryByRole('region', { name: 'AI explanation' })).not.toBeInTheDocument()
    expect(callsTo(fetch, EXPLAIN_URL)).toHaveLength(1)
  })

  it("a server that cannot be reached gives the page's own friendly line", async () => {
    const fetch = fakeFetch(explainReplies())
    const inner = fetch.getMockImplementation()!
    fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === EXPLAIN_URL) throw new TypeError('Failed to fetch')
      return inner(url, init)
    })
    renderAt('/graph', <GraphPage />)
    await drawAurora()

    fireEvent.click(within(panel()).getByRole('button', { name: 'Explain this' }))

    expect(await within(panel()).findByRole('alert')).toHaveTextContent(/cannot be reached|could not be made/)
    expect(EXPLAIN_FAILED).toBe('The explanation could not be made - please try again.')
  })

  it("remembers each node's text: going back to a node (or to the page) asks no AI again", async () => {
    const fetch = fakeFetch(explainReplies())
    const first = renderAt('/graph', <GraphPage />)
    await drawAurora()
    fireEvent.click(within(panel()).getByRole('button', { name: 'Explain this' }))
    await within(panel()).findByText(AURORA_TEXT.text)

    handler('click')({ dataType: 'node', data: { id: 'product:45' } })              // another node: its own button
    expect(await within(panel()).findByText('INR 90,00,000.00')).toBeInTheDocument()
    expect(within(panel()).queryByText(AURORA_TEXT.text)).not.toBeInTheDocument()
    fireEvent.click(within(panel()).getByRole('button', { name: 'Explain this' }))
    const card = await within(panel()).findByRole('region', { name: 'AI explanation' })
    expect(within(card).getByText(MOTOR_TEXT.text)).toBeInTheDocument()
    expect(within(card).getByText('AI · Groq gpt-oss-120b (2nd key) · the second Groq key answered · 410 tokens')).toBeInTheDocument()

    handler('click')({ dataType: 'node', data: { id: 'customer:3680' } })           // back to Aurora
    expect(await within(panel()).findByText(AURORA_TEXT.text)).toBeInTheDocument()
    expect(within(panel()).queryByRole('button', { name: 'Explain this' })).not.toBeInTheDocument()

    first.unmount()                                                                 // another page and back
    renderAt('/graph', <GraphPage />)
    expect(await within(panel()).findByText(AURORA_TEXT.text)).toBeInTheDocument()
    expect(callsTo(fetch, EXPLAIN_URL)).toEqual([{ type: 'customer', id: '3680', fy: '' },
      { type: 'product', id: '45', fy: '' }])                                      // one call per node, no more
  })

  it('another FY is another explanation, and Reset forgets them', async () => {
    const fetch = fakeFetch(explainReplies({
      '/api/graph/node?type=customer&id=3680&fy=2526&limit=25': { body: { ...AURORA_REPLY, period: PERIOD_2526 } },
    }))
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    fireEvent.click(within(panel()).getByRole('button', { name: 'Explain this' }))
    await within(panel()).findByText(AURORA_TEXT.text)

    fireEvent.change(screen.getByLabelText('Period'), { target: { value: '2526' } })
    await within(panel()).findByText('FY 2025-26 (01-Apr-2025 to 31-Mar-2026)')
    fireEvent.click(within(panel()).getByRole('button', { name: 'Explain this' }))
    await within(panel()).findByText(AURORA_TEXT.text)
    expect(callsTo(fetch, EXPLAIN_URL)).toEqual([{ type: 'customer', id: '3680', fy: '' },
      { type: 'customer', id: '3680', fy: '2526' }])

    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    fireEvent.change(screen.getByLabelText('Period'), { target: { value: '' } })
    await drawAurora()
    expect(await within(panel()).findByRole('button', { name: 'Explain this' })).toBeEnabled()  // forgotten
  })
})

describe('GraphPage full screen and hide details (04-Nov)', () => {
  const chartHeight = () => (document.querySelector('.echart') as HTMLElement).style.height

  it('Hide details gives the graph the panel room, Show details brings it back; kept in this browser', async () => {
    fakeFetch(replies())
    const first = renderAt('/graph', <GraphPage />)
    await drawAurora()

    fireEvent.click(screen.getByRole('button', { name: 'Hide details »' }))
    expect(screen.queryByRole('complementary', { name: 'Node details' })).not.toBeInTheDocument()
    expect(document.querySelector('.graph-layout')).toHaveClass('no-panel')
    expect(window.localStorage.getItem('mi.graphPanel')).toBe('hidden')

    first.unmount()                                                                 // another page and back
    renderAt('/graph', <GraphPage />)
    await waitFor(() => expect(lastChart()?.types()).toEqual(['graph']))
    expect(screen.queryByRole('complementary', { name: 'Node details' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '« Show details' }))
    expect(screen.getByRole('complementary', { name: 'Node details' })).toBeInTheDocument()
    expect(window.localStorage.getItem('mi.graphPanel')).toBeNull()
  })

  it('Full screen shows the graph on the whole screen, taller; Esc and Exit full screen come back', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    expect(chartHeight()).toBe('580px')

    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))
    expect(screen.getByRole('dialog', { name: 'Knowledge graph, full screen' })).toHaveClass('full')
    expect(chartHeight()).toBe(`${Math.max(360, window.innerHeight - 150)}px`)
    handler('dblclick')({ dataType: 'node', data: { id: MOTOR.id } })               // going in still works
    await waitFor(() => expect(nodeIds()).toContain('category:Hydraulic motors'))

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(chartHeight()).toBe('580px')

    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))
    fireEvent.click(screen.getByRole('button', { name: 'Exit full screen' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('GraphPage smarter search (05-Nov): type words, close spellings, Ask the Assistant instead - no AI while typing', () => {
  const box = () => screen.getByRole('combobox', { name: 'Search' })

  it('shows the hint while the box is empty', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    expect(screen.getByText(SEARCH_HINT)).toBeInTheDocument()
    expect(SEARCH_HINT).toBe('Type a name, or a word like customer, product, category, sales person or state')
    fireEvent.change(box(), { target: { value: 'Aurora' } })
    await screen.findByRole('option', { name: /Aurora Hydraulics Private Limited/ })
    expect(screen.queryByText(SEARCH_HINT)).not.toBeInTheDocument()
  })

  it('"customer" lists the top customers by net sales and picking one draws its graph', async () => {
    const top = { ...AURORA, sub: 'Chennai, Tamil Nadu' }
    fakeFetch(replies({
      '/api/graph/search?q=customer': { body: { q: 'customer', match: 'top', match_type: 'customer', fuzzy: false,
        note: 'Top 2 customers by net sales (all data up to today)',
        results: [top, node('customer', '14', 'Kaveri Pumps Limited', 5000000, { sub: 'Coimbatore, Tamil Nadu' })] } },
    }))
    renderAt('/graph', <GraphPage />)
    fireEvent.change(box(), { target: { value: 'customer' } })
    const options = within(await screen.findByRole('listbox', { name: 'Matching nodes' })).getAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual([
      'Aurora Hydraulics Private LimitedCustomer · Chennai, Tamil Nadu · 2,90,88,275.00',
      'Kaveri Pumps LimitedCustomer · Coimbatore, Tamil Nadu · 50,00,000.00',
    ])
    expect(screen.getByText('Top 2 customers by net sales (all data up to today)')).toBeInTheDocument()
    expect(screen.queryByText('Did you mean')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Ask the Assistant instead/ })).not.toBeInTheDocument()
    fireEvent.click(options[0])
    await waitFor(() => expect(lastChart()?.types()).toEqual(['graph']))
    expect(nodeIds()[0]).toBe('customer:3680')
  })

  it('a close spelling says "Did you mean" on its hit', async () => {
    fakeFetch(replies({
      '/api/graph/search?q=aurra': { body: { q: 'aurra', match: 'name', match_type: '', fuzzy: true,
        note: 'No exact match for "aurra" - did you mean one of these?',
        results: [{ ...AURORA, fuzzy: true }, node('customer', '32', 'Aurora Fluid Power Limited', 2691000)] } },
    }))
    renderAt('/graph', <GraphPage />)
    fireEvent.change(box(), { target: { value: 'aurra' } })
    const fuzzy = await screen.findByRole('option', { name: /Aurora Hydraulics Private Limited/ })
    expect(within(fuzzy).getByText('Did you mean')).toBeInTheDocument()
    expect(within(screen.getByRole('option', { name: /Aurora Fluid Power/ })).queryByText('Did you mean')).not.toBeInTheDocument()
    expect(screen.getByText('No exact match for "aurra" - did you mean one of these?')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Ask the Assistant instead/ })).not.toBeInTheDocument()
  })

  it('only when nothing is found: "Ask the Assistant instead" links to /new?q=<the text>', async () => {
    fakeFetch(replies({
      '/api/graph/search?q=blue+widgets+%26+more': { body: { q: 'blue widgets & more', results: [] } },
    }))
    renderAt('/graph', <GraphPage />)
    expect(screen.queryByRole('link', { name: /Ask the Assistant instead/ })).not.toBeInTheDocument()
    fireEvent.change(box(), { target: { value: 'blue widgets & more' } })
    expect(await screen.findByText('Nothing found for "blue widgets & more".')).toBeInTheDocument()
    const ask = screen.getByRole('link', { name: /Ask the Assistant instead/ })
    expect(ask).toHaveAttribute('href', '/new?q=blue%20widgets%20%26%20more')
    fireEvent.change(box(), { target: { value: '' } })                              // cleared: the link goes
    expect(screen.queryByRole('link', { name: /Ask the Assistant instead/ })).not.toBeInTheDocument()
    expect(screen.getByText(SEARCH_HINT)).toBeInTheDocument()
  })

  it('"Ask the Assistant instead" only fills the question box - nothing is sent until Ask is pressed', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA }, '/api/graph/search?q=blue+widgets': { body: { q: 'blue widgets', results: [] } } })
    window.history.pushState(null, '', '/graph')
    render(<App />)
    fireEvent.change(await screen.findByRole('combobox', { name: 'Search' }, { timeout: 4000 }), { target: { value: 'blue widgets' } })
    fireEvent.click(await screen.findByRole('link', { name: /Ask the Assistant instead/ }))
    expect(await screen.findByLabelText('Your question', {}, { timeout: 4000 })).toHaveValue('blue widgets')
    expect(window.location.pathname + window.location.search).toBe('/new?q=blue%20widgets')
    expect(fetch.mock.calls.filter(([, init]) => (init?.method ?? 'GET') !== 'GET')).toEqual([])  // no question sent
  })
})

describe('GraphPage search counts and "Show more" (05-Nov: "why only 10-12 customers?")', () => {
  const box = () => screen.getByRole('combobox', { name: 'Search' })
  const list = () => screen.getByRole('listbox', { name: 'Matching nodes' })
  const customers = (from: number, count: number) => Array.from({ length: count }, (_, i) =>
    node('customer', String(1000 + from + i), `Customer ${String(from + i).padStart(2, '0')}`, 100000 - (from + i)))
  const topNote = (shown: number) => `Top ${shown} of 4,982 customers by net sales (all data up to today) - type more to narrow`
  const page = (from: number) => ({ body: { q: 'customer', match: 'top', match_type: 'customer', fuzzy: false, total: 4982,
    note: topNote(from + 10), results: customers(from, 10) } })
  const pages = (extra = {}) => replies({
    '/api/graph/search?q=customer': page(0),
    ...Object.fromEntries([10, 20, 30, 40].map((from) => [`/api/graph/search?q=customer&offset=${from}&limit=10`, page(from)])),
    ...extra,
  })
  const labels = () => within(list()).getAllByRole('option').map((o) => o.querySelector('.font-semibold')?.textContent ?? o.textContent)

  it('says how many there are in all; Show more adds 10 with a spinner and keeps the list open', async () => {
    const fetch = fakeFetch(pages())
    renderAt('/graph', <GraphPage />)
    fireEvent.change(box(), { target: { value: 'customer' } })
    await screen.findByRole('option', { name: /Customer 09/ })
    expect(screen.getByText(topNote(10))).toBeInTheDocument()
    expect(within(list()).getAllByRole('option')).toHaveLength(11)                 // 10 hits + Show more

    const more = within(list()).getByRole('option', { name: 'Show more' })
    expect(fireEvent.mouseDown(more)).toBe(false)                                  // the box keeps the focus: the list stays
    fireEvent.click(more)
    expect(within(list()).getByRole('option', { name: /Loading more/ })).toHaveAttribute('aria-busy', 'true')

    expect(await screen.findByText(topNote(20))).toBeInTheDocument()
    expect(labels()).toEqual([...customers(0, 20).map((n) => n.label), 'Show more'])  // appended, in order
    expect(fetch.mock.calls.map(([url]) => url)).toContain('/api/graph/search?q=customer&offset=10&limit=10')
    expect(box()).toHaveAttribute('aria-expanded', 'true')
  })

  it('the arrow keys reach Show more, Enter loads 10 more, and Enter picks a new hit', async () => {
    fakeFetch(pages({ '/api/graph/node?type=customer&id=1010&limit=25': { body: { ...AURORA_REPLY,
      node: customers(10, 1)[0], neighbours: [], edges: [], groups: [], notes: [] } } }))
    renderAt('/graph', <GraphPage />)
    fireEvent.change(box(), { target: { value: 'customer' } })
    await screen.findByRole('option', { name: /Customer 09/ })

    for (let i = 0; i < 10; i += 1) fireEvent.keyDown(box(), { key: 'ArrowDown' })
    expect(box()).toHaveAttribute('aria-activedescendant', 'graph-hit-more')
    expect(within(list()).getByRole('option', { name: 'Show more' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(box(), { key: 'Enter' })

    await screen.findByRole('option', { name: /Customer 19/ })
    expect(box()).toHaveAttribute('aria-activedescendant', 'graph-hit-10')        // on the first new hit
    fireEvent.keyDown(box(), { key: 'ArrowUp' })
    expect(box()).toHaveAttribute('aria-activedescendant', 'graph-hit-9')
    fireEvent.keyDown(box(), { key: 'ArrowDown' })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await waitFor(() => expect(nodeIds()).toEqual(['customer:1010']))
  })

  it('at 50 hits "Showing 50 - type more to narrow" replaces the button', async () => {
    fakeFetch(pages())
    renderAt('/graph', <GraphPage />)
    fireEvent.change(box(), { target: { value: 'customer' } })
    await screen.findByRole('option', { name: /Customer 09/ })
    for (const shown of [20, 30, 40, 50]) {
      fireEvent.click(within(list()).getByRole('option', { name: 'Show more' }))
      expect(await screen.findByText(topNote(shown))).toBeInTheDocument()
    }
    expect(AT_MAX).toBe(`Showing ${MAX_HITS} - type more to narrow`)
    expect(screen.getByText(AT_MAX)).toBeInTheDocument()
    expect(within(list()).queryByRole('option', { name: 'Show more' })).not.toBeInTheDocument()
    expect(within(list()).getAllByRole('option')).toHaveLength(50)
  })

  it('a new search ignores a Show more reply that comes late', async () => {
    let release!: () => void
    const gate = new Promise<void>((done) => { release = done })
    const fetch = fakeFetch(pages())
    const answer = fetch.getMockImplementation()!
    fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes('offset=10')) await gate                                  // this one is slow
      return answer(url, init)
    })
    renderAt('/graph', <GraphPage />)
    fireEvent.change(box(), { target: { value: 'customer' } })
    await screen.findByRole('option', { name: /Customer 09/ })
    fireEvent.click(within(list()).getByRole('option', { name: 'Show more' }))
    expect(within(list()).getByRole('option', { name: /Loading more/ })).toBeInTheDocument()

    fireEvent.change(box(), { target: { value: 'Aurora' } })
    await screen.findByRole('option', { name: /Aurora Fluid Power/ })
    release()
    await new Promise((done) => setTimeout(done, 30))
    expect(labels()).toEqual(['Aurora Hydraulics Private Limited', 'Aurora Fluid Power Limited'])  // no old page added
    expect(screen.queryByText(topNote(20))).not.toBeInTheDocument()
    expect(within(list()).queryByRole('option', { name: /Show more|Loading more/ })).not.toBeInTheDocument()
  })

  it('close spellings and searches that fit get no Show more', async () => {
    fakeFetch(replies({
      '/api/graph/search?q=aurra': { body: { q: 'aurra', match: 'name', fuzzy: true, total: 30,
        note: 'No exact match for "aurra" - did you mean one of these?', results: [{ ...AURORA, fuzzy: true }] } },
      '/api/graph/search?q=kaveri': { body: { q: 'kaveri', match: 'name', fuzzy: false, total: 1, note: '',
        results: [node('customer', '14', 'Kaveri Pumps Limited', null)] } },
    }))
    renderAt('/graph', <GraphPage />)
    fireEvent.change(box(), { target: { value: 'aurra' } })
    await screen.findByRole('option', { name: /Aurora Hydraulics/ })
    expect(within(list()).queryByRole('option', { name: 'Show more' })).not.toBeInTheDocument()
    fireEvent.change(box(), { target: { value: 'kaveri' } })
    await screen.findByRole('option', { name: /Kaveri Pumps/ })
    expect(within(list()).getAllByRole('option')).toHaveLength(1)
  })
})


describe('GraphPage zooms only on the cards (05-Nov: "if I scroll in any empty space it zooms out")', () => {
  // ECharts' own layout on the fake chart: the 4 cards' middles between (100,100) and (300,200) on the screen.
  // `view` stands in for the zoom and pan (convertToPixel follows it, as in ECharts). Near = 110 px (half a card).
  const SPOTS: [number, number][] = [[100, 100], [300, 200], [200, 150], [150, 180]]
  function fakeLayout(chart: ReturnType<typeof lastChart>, view = { scale: 1, dx: 0, dy: 0 }) {
    const ids = nodeIds()
    Object.assign(chart, {
      getModel: () => ({ getSeriesByIndex: () => ({ getData: () => ({
        each: (fn: (i: number) => void) => ids.forEach((_, i) => fn(i)),
        getItemLayout: (i: number) => SPOTS[i], getId: (i: number) => ids[i],
      }) }) }),
      convertToPixel: (_finder: unknown, [x, y]: number[]) => [x * view.scale + view.dx, y * view.scale + view.dy],
    })
    return view
  }

  // ECharts listens for the wheel on a box inside the chart's own box: a stand-in that says what reached it
  function wheelOn() {
    const inner = document.createElement('div')
    document.querySelector('.echart')!.appendChild(inner)
    const reached = vi.fn()
    inner.addEventListener('wheel', reached)
    return (clientX: number, clientY: number) => {
      reached.mockClear()
      const event = new WheelEvent('wheel', { bubbles: true, cancelable: true, clientX, clientY, deltaY: 100 })
      inner.dispatchEvent(event)
      return { zooms: reached.mock.calls.length > 0, prevented: event.defaultPrevented }
    }
  }

  it('a wheel on the cards (or just around them) zooms; on the empty space the page scrolls', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    const chart = await drawAurora()
    expect(chart.option!.series[0].roamTrigger).toBe('global')
    const view = fakeLayout(chart)
    const wheel = wheelOn()

    expect(wheel(200, 150)).toEqual({ zooms: true, prevented: false })            // among the cards
    expect(wheel(400, 300).zooms).toBe(true)                                        // within 110 px of the last middle
    expect(wheel(600, 500)).toEqual({ zooms: false, prevented: false })            // empty space: the page scrolls
    expect(wheel(100, -20).zooms).toBe(false)                                      // 120 px above the cards

    Object.assign(view, { scale: 2, dx: 0, dy: 0 })                                // zoomed in: the cards grew
    expect(wheel(600, 400).zooms).toBe(true)
    Object.assign(view, { scale: 0.5, dx: -50, dy: 0 })                            // zoomed out and moved left
    expect(wheel(260, 150).zooms).toBe(false)
    expect(wheel(50, 70).zooms).toBe(true)
  })

  it('in full screen too the wheel zooms only on the cards (05-Nov: "even in full screen not on empty space")', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    fakeLayout(await drawAurora())

    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))
    expect(wheelOn()(600, 500).zooms).toBe(false)                                  // empty space: no zoom
    expect(wheelOn()(200, 150).zooms).toBe(true)                                   // on the cards: zoom
    fireEvent.click(screen.getByRole('button', { name: 'Exit full screen' }))
    expect(wheelOn()(600, 500).zooms).toBe(false)
  })

  it('Fit draws the whole tree again at normal zoom, keeping the selected card marked', async () => {
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    const chart = await drawAurora()
    Object.assign(chart, { getOption: () => ({ series: [{ zoom: 3, center: [1, 2] }] }) })
    const before = chart.option

    fireEvent.click(screen.getByRole('button', { name: 'Fit' }))
    const series = chart.option!.series[0]
    expect(chart.option).not.toBe(before)                                         // a new option: zoom 1, framed
    expect(series.zoom).toBeUndefined()
    expect(series.center).toBeUndefined()
    expect(cardOf(AURORA.id)).toContain(`stroke="${TYPE_COLOURS.customer}" stroke-width="2"`)
  })
})

describe('GraphPage Browse (09-Dec: "people don\'t remember names")', () => {
  const customer = (i: number) => ({ id: `customer:${100 + i}`, type: 'customer', label: `Customer ${String(i).padStart(2, '0')}`,
    sub: 'Tamil Nadu', sales: 1000000 - i, sales_text: `INR ${10 - i / 10} L`, invoices: 30 - (i % 30) })
  const page = (from: number, count: number, total = 30, extra = {}) => ({ body: { type: 'customer', name: 'Customers', total,
    offset: from, limit: 24, parent: null, period: PERIOD, items: Array.from({ length: count }, (_, i) => customer(from + i)), ...extra } })
  const LIST = '/api/graph/browse?type=customer&limit=24'
  const browseReplies = (extra = {}) => replies({
    [LIST]: page(0, 24),
    '/api/graph/browse?type=customer&offset=24&limit=24': page(24, 6),
    '/api/graph/browse?type=customer&q=Customer+0&limit=24': page(0, 2, 2),
    '/api/graph/node?type=customer&id=105&limit=25': { body: { ...AURORA_REPLY, node: node('customer', '105', 'Customer 05', 999995) } },
    ...extra,
  })
  const start = () => screen.getByRole('region', { name: 'Browse' })
  const list = () => screen.getByRole('region', { name: 'Browse customers' })

  it('the start page: one big card per list with how many and their net sales; a click opens that list', async () => {
    const fetch = fakeFetch(browseReplies())
    renderAt('/graph', <GraphPage />)
    const cards = await within(start()).findAllByRole('button', { name: /with sales/ })
    expect(cards.map((card) => card.textContent)).toEqual([
      'Customers4,982 with salesINR 328 Cr', 'Products1,290 with salesINR 327 Cr', 'Categories41 with salesINR 327 Cr',
      'Sales people18 with salesINR 328 Cr', 'States / countries33 with salesINR 328 Cr', 'Sale types3 with salesINR 328 Cr'])
    expect(cards[0]).toHaveStyle({ borderLeftColor: TYPE_COLOURS.customer })

    fireEvent.click(cards[0])
    expect(await within(list()).findByText('Customer 00')).toBeInTheDocument()
    expect(within(list()).getByText('Showing 24 of 30 · the biggest by net sales first · All data up to today')).toBeInTheDocument()
    expect(fetch.mock.calls.map(([url]) => url)).toContain(LIST)
  })

  it('a list: cards biggest first with their place, sales and invoices; the filter asks again with q; Show more adds the next 24', async () => {
    const fetch = fakeFetch(browseReplies())
    renderAt('/graph', <GraphPage />)
    fireEvent.click(await within(start()).findByRole('button', { name: /^Customers/ }))
    const first = await within(list()).findByRole('button', { name: /Customer 00/ })
    expect(first).toHaveTextContent('Customer 00Tamil NaduINR 10 L30 invoices')
    expect(within(list()).getAllByRole('button', { name: /^Customer \d/ })).toHaveLength(24)

    fireEvent.click(within(list()).getByRole('button', { name: 'Show more' }))
    expect(await within(list()).findByText('Customer 29')).toBeInTheDocument()
    expect(within(list()).getAllByRole('button', { name: /^Customer \d/ })).toHaveLength(30)
    expect(within(list()).queryByRole('button', { name: 'Show more' })).not.toBeInTheDocument()   // all 30 shown
    expect(fetch.mock.calls.map(([url]) => url)).toContain('/api/graph/browse?type=customer&offset=24&limit=24')

    fireEvent.change(within(list()).getByRole('searchbox', { name: 'Filter customers' }), { target: { value: 'Customer 0' } })
    // 09-Dec: the animated cards take longer to draw again when all test files run at once
    await waitFor(() => expect(within(list()).getAllByRole('button', { name: /^Customer \d/ })).toHaveLength(2), { timeout: 5000 })
    expect(fetch.mock.calls.map(([url]) => url)).toContain('/api/graph/browse?type=customer&q=Customer+0&limit=24')
    expect(fetch.mock.calls.filter(([url]) => String(url).includes('q=Customer+')).length).toBe(1)  // once, after the last key
  })

  it('a card opens its tree; the path starts "Browse › Customers"; Browse brings the start page back, and the graph', async () => {
    fakeFetch(browseReplies())
    renderAt('/graph', <GraphPage />)
    fireEvent.click(await within(start()).findByRole('button', { name: /^Customers/ }))
    fireEvent.click(await within(list()).findByRole('button', { name: /Customer 05/ }))

    await waitFor(() => expect(lastChart()?.types()).toEqual(['graph']))
    expect(nodeIds()[0]).toBe('customer:105')
    const path = screen.getByRole('navigation', { name: 'Path' })
    expect(within(path).getByRole('list').textContent).toBe('BrowseCustomersCustomer 05')

    fireEvent.click(within(path).getByRole('button', { name: 'Customers' }))         // the list again
    expect(await within(list()).findByText('Customer 00')).toBeInTheDocument()
    fireEvent.click(within(list()).getByRole('button', { name: 'Browse' }))           // the start page
    expect(start()).toBeInTheDocument()
    fireEvent.click(within(start()).getByRole('button', { name: /Back to Customer 05/ }))
    expect(screen.getByRole('navigation', { name: 'Path' })).toBeInTheDocument()     // the graph as it was left

    fireEvent.click(screen.getAllByRole('button', { name: /^Browse$/ })[0])           // the button by Reset
    expect(start()).toBeInTheDocument()
  })

  it('the lists follow the FY filter', async () => {
    const fetch = fakeFetch(browseReplies({
      '/api/graph/types?fy=2526': { body: { ...TYPES, period: PERIOD_2526 } },
      '/api/graph/browse?type=customer&fy=2526&limit=24': page(0, 3, 3, { period: PERIOD_2526 }),
    }))
    renderAt('/graph', <GraphPage />)
    await within(start()).findByRole('button', { name: /^Customers/ })
    fireEvent.change(screen.getByLabelText('Period'), { target: { value: '2526' } })
    await waitFor(() => expect(fetch.mock.calls.map(([url]) => url)).toContain('/api/graph/types?fy=2526'))
    expect(await within(start()).findByText(/FY 2025-26/)).toBeInTheDocument()

    fireEvent.click(within(start()).getByRole('button', { name: /^Customers/ }))
    expect(await within(list()).findByText('Showing 3 of 3 · the biggest by net sales first · FY 2025-26')).toBeInTheDocument()
  })

  it('"See all" on the graph and in the panel opens the list within the top node; "All products" drops it', async () => {
    const PRODUCTS_OF = '/api/graph/browse?type=product&limit=24&step=customer%3A3680'   // 10-Dec: within the path
    const fetch = fakeFetch(browseReplies({
      [PRODUCTS_OF]: { body: { type: 'product', name: 'Products', total: 105, offset: 0, limit: 24, period: PERIOD,
        parent: { id: AURORA.id, type: 'customer', label: AURORA.label }, path: [{ id: AURORA.id, type: 'customer', label: AURORA.label }],
        items: [{ id: 'product:45', type: 'product', label: 'Hydraulic motor HM-346-1B', sub: 'FG00045 · Hydraulic motors',
          sales: 1250000, sales_text: 'INR 12.5 L', invoices: 3 }] } },
      '/api/graph/browse?type=product&limit=24': { body: { type: 'product', name: 'Products', total: 0, offset: 0, limit: 24,
        period: PERIOD, parent: null, items: [] } },
    }))
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    expect(extraIds()).toEqual(['all:product'])                                     // 1 of 105 drawn: See all

    click('all:product')
    const products = await screen.findByRole('region', { name: 'Browse products' })
    expect(await within(products).findByText('Hydraulic motor HM-346-1B')).toBeInTheDocument()
    expect(within(products).getByRole('heading')).toHaveTextContent('Products of Aurora Hydraulics Private Limited')
    expect(fetch.mock.calls.map(([url]) => url)).toContain(PRODUCTS_OF)

    fireEvent.click(within(products).getByRole('button', { name: /Back to Aurora/ }))
    const panel = screen.getByRole('complementary', { name: 'Node details' })
    fireEvent.click(within(panel).getByRole('button', { name: 'See all 105 products' }))   // the panel's link group
    expect(await within(screen.getByRole('region', { name: 'Browse products' })).findByText('Hydraulic motor HM-346-1B')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /See all 1 sales/ })).not.toBeInTheDocument()    // not a list Browse has

    fireEvent.click(screen.getByRole('button', { name: 'All products' }))           // without the parent
    expect(await screen.findByText('No products with sales in this period.')).toBeInTheDocument()

    // picking a product of the list: 10-Dec - it goes on with the path, "Browse › Aurora … › motor"
    fireEvent.click(screen.getByRole('button', { name: /Back to Aurora/ }))
    await waitFor(() => expect(extraIds()).toEqual(['all:product']))               // the graph drawn again
    click('all:product')
    fireEvent.click(await within(await screen.findByRole('region', { name: 'Browse products' })).findByRole('button', { name: /Hydraulic motor/ }))
    await waitFor(() => expect(nodeIds()[0]).toBe('product:45'))
    expect(fetch.mock.calls.map(([url]) => url)).toContain(pathUrl([AURORA.id, 'product:45']))
    const nav = screen.getByRole('navigation', { name: 'Path' })
    expect(within(nav).getByRole('button', { name: 'Aurora Hydraulics Private Limited' })).toBeInTheDocument()
    expect(within(nav).getByText('Hydraulic motor HM-346-1B')).toHaveAttribute('aria-current', 'step')
  })

  it('says clearly when a list cannot be read, with Try again', async () => {
    const fetch = fakeFetch(browseReplies({
      '/api/graph/types': { status: 503, body: { detail: 'The SS Manufacturing data (MySQL) cannot be read right now - please try again in a minute.' } },
    }))
    renderAt('/graph', <GraphPage />)
    expect(await within(start()).findByRole('alert')).toHaveTextContent('cannot be read right now')
    fireEvent.click(within(start()).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(fetch.mock.calls.filter(([url]) => url === '/api/graph/types')).toHaveLength(2))
    expect(callsTo(fetch, '/api/graph/types', 'GET')).toHaveLength(2)
  })
})

describe('GraphPage: the path is a filter (10-Dec: "Customer A -> Rekha shows ALL of Rekha\'s customers ... an endless loop")', () => {
  const DATES = { data_from: '03-Apr-2026', data_to: '02-Nov-2026' }
  const PUMP = node('product', '46', 'Trochoid pump TP-120', 3000000, { sub: 'FG00046 · Trochoid pumps' })
  const TROCHOID = node('category', 'Trochoid pumps', 'Trochoid pumps', 3000000)
  const DOMESTIC = node('sale_type', 'Domestic', 'Domestic', 4250000)
  const link = (source: string, target: string, type: string, amount: number, quantity: number, invoices: number): GraphEdge => ({
    ...edge(source, target, type, amount), quantity, quantity_text: String(quantity), invoices, invoices_text: String(invoices) })
  // Aurora -> Priya: only what Priya sold to Aurora - its products, categories and sale types (no customers, no state)
  const PRIYA_PATH: GraphNodeReply = {
    node: { ...PRIYA, amount: 4250000, amount_text: '42,50,000.00', quantity: 30, quantity_text: '30', invoices: 7,
      invoices_text: '7', ...DATES, last_invoice: '02-Nov-2026', within: AURORA.label, path_state: 'open',
      ask: 'Net sales by product for customer Aurora Hydraulics Private Limited, sales person Priya Iyer up to today' },
    path: [AURORA, PRIYA], period: PERIOD, state: 'open', left: ['product', 'category', 'sale_type'],
    fixed: [{ type: 'state', by: 'customer' }],
    neighbours: [{ ...MOTOR, amount: 1250000 }, { ...PUMP, amount: 3000000 }, { ...HYDRAULIC, amount: 1250000 },
      TROCHOID, DOMESTIC],
    edges: [link(PRIYA.id, MOTOR.id, 'BOUGHT', 1250000, 10, 3), link(PRIYA.id, PUMP.id, 'BOUGHT', 3000000, 20, 4),
      link(PRIYA.id, HYDRAULIC.id, 'IN_CATEGORY', 1250000, 10, 3), link(PRIYA.id, TROCHOID.id, 'IN_CATEGORY', 3000000, 20, 4),
      link(PRIYA.id, DOMESTIC.id, 'BUYS_AS', 4250000, 30, 7)],
    groups: [{ edge: 'BOUGHT', type: 'product', shown: 2, total: 40 }, { edge: 'IN_CATEGORY', type: 'category', shown: 2, total: 2 },
      { edge: 'BUYS_AS', type: 'sale_type', shown: 1, total: 1 }],
    notes: [],
  }
  // Aurora -> Priya -> the motor: a product reached ends the path, with the numbers of that exact combination
  const END_NOTE = 'End of this path: these are the numbers of this exact combination in All data up to today (21-Dec-2025 to 04-Nov-2026).'
  const MOTOR_END: GraphNodeReply = {
    node: { ...MOTOR, amount: 1250000, amount_text: '12,50,000.00', quantity: 10, quantity_text: '10', invoices: 3,
      invoices_text: '3', ...DATES, last_invoice: '21-Oct-2026', within: `${AURORA.label} › Priya Iyer`, path_state: 'end' },
    path: [AURORA, PRIYA, MOTOR], period: PERIOD, state: 'end', left: [], fixed: [{ type: 'state', by: 'customer' }],
    neighbours: [], edges: [], groups: [], notes: [END_NOTE],
  }
  const EMPTY_NOTE = 'No sales for this combination in FY 2025-26 (01-Apr-2025 to 31-Mar-2026).'
  const MOTOR_EMPTY: GraphNodeReply = {
    ...MOTOR_END, period: PERIOD_2526, state: 'empty', notes: [EMPTY_NOTE],
    node: { ...MOTOR_END.node, amount: 0, amount_text: '0.00', quantity: 0, quantity_text: '0', invoices: 0, invoices_text: '0',
      data_from: '', data_to: '', last_invoice: '', path_state: 'empty' },
  }
  const PRODUCTS_IN_PATH = '/api/graph/browse?type=product&limit=24&step=customer%3A3680&step=sales_person%3A4'
  const pathReplies = (extra = {}) => replies({
    [pathUrl([AURORA.id, PRIYA.id])]: { body: PRIYA_PATH },
    [pathUrl([AURORA.id, PRIYA.id, MOTOR.id])]: { body: MOTOR_END },
    [pathUrl([AURORA.id, PRIYA.id, MOTOR.id], '2526')]: { body: MOTOR_EMPTY },
    '/api/graph/node?type=sales_person&id=4&limit=25': { body: { ...AURORA_REPLY, node: PRIYA, neighbours: [], edges: [], groups: [] } },
    [PRODUCTS_IN_PATH]: { body: { type: 'product', name: 'Products', total: 40, offset: 0, limit: 24, period: PERIOD,
      parent: { id: PRIYA.id, type: 'sales_person', label: PRIYA.label },
      path: [{ id: AURORA.id, type: 'customer', label: AURORA.label }, { id: PRIYA.id, type: 'sales_person', label: PRIYA.label }],
      items: [{ id: PUMP.id, type: 'product', label: PUMP.label, sub: PUMP.sub, sales: 3000000, sales_text: 'INR 30 L', invoices: 4 }] } },
    ...extra,
  })
  const panel = () => screen.getByRole('complementary', { name: 'Node details' })
  const path = () => screen.getByRole('navigation', { name: 'Path' })

  async function intoPriya(fetch: ReturnType<typeof fakeFetch>) {
    await drawAurora()
    dblclick(PRIYA.id)
    await waitFor(() => expect(nodeIds()[0]).toBe(PRIYA.id))
    expect(fetch.mock.calls.map(([url]) => url)).toContain(pathUrl([AURORA.id, PRIYA.id]))
  }

  it('Customer -> Sales person: only what that person sold to that customer; a type of the path is never offered again', async () => {
    const fetch = fakeFetch(pathReplies())
    renderAt('/graph', <GraphPage />)
    await intoPriya(fetch)

    // the products, categories and sale type of the pair - no customers (Aurora is in the path), no state (fixed)
    expect(nodeIds()).toEqual([PRIYA.id, PUMP.id, MOTOR.id, TROCHOID.id, HYDRAULIC.id, DOMESTIC.id])
    expect(cardOf(MOTOR.id)).toContain('INR 12.5 L · 3 invoices')                 // the pair's numbers on the card
    expect(cardOf(PRIYA.id)).toContain('INR 42.5 L · 7 invoices')                  // the top card: the whole combination
    expect(within(path()).getByRole('button', { name: AURORA.label })).toBeInTheDocument()
    expect(within(path()).getByText('Priya Iyer')).toHaveAttribute('aria-current', 'step')
    expect(within(path()).getByText(/the next row shows only what matches the whole path · State \/ country is fixed by the customer/))
      .toBeInTheDocument()
    expect(within(panel()).getByText(AURORA.label)).toBeInTheDocument()          // "Within Aurora ..."
    expect(within(panel()).getByText('INR 42,50,000.00')).toBeInTheDocument()
    expect(within(panel()).getByText('Bought · products (top 2 of 40)')).toBeInTheDocument()

    // a card under it: its numbers in this path above its own totals; Open goes on with the path
    click(MOTOR.id)
    expect(await within(panel()).findByText('INR 12,50,000.00 · qty 10 · 3 invoices')).toBeInTheDocument()
    expect(within(panel()).getByText('In this path · with Priya Iyer')).toBeInTheDocument()
    expect(within(panel()).getByRole('button', { name: 'Open' })).toBeEnabled()
    expect(within(panel()).getByRole('button', { name: 'Open on its own' })).toBeEnabled()
  })

  it('a product reached ends the path: "End of this path" with the numbers of that combination, no more rows', async () => {
    const fetch = fakeFetch(pathReplies())
    renderAt('/graph', <GraphPage />)
    await intoPriya(fetch)
    const later = Date.now() + 1000
    vi.spyOn(Date, 'now').mockReturnValue(later)

    dblclick(MOTOR.id)
    await waitFor(() => expect(nodeIds()).toEqual([MOTOR.id]))                    // the top card alone
    expect(fetch.mock.calls.map(([url]) => url)).toContain(pathUrl([AURORA.id, PRIYA.id, MOTOR.id]))
    expect(cardOf(MOTOR.id)).toContain('End of this path · last invoice 21-Oct-2026')
    expect(cardOf(MOTOR.id)).toContain('INR 12.5 L · 3 invoices · qty 10')
    expect(within(panel()).getByRole('status')).toHaveTextContent(END_NOTE)
    expect(within(panel()).getByText('21-Oct-2026')).toBeInTheDocument()         // the last invoice
    expect(within(panel()).getByText(`${AURORA.label} › Priya Iyer`)).toBeInTheDocument()
    expect(within(path()).getByText(/End of this path · go back a step, or open a card on its own/)).toBeInTheDocument()
    expect(within(path()).getAllByRole('button').map((b) => b.textContent).slice(0, 4))
      .toEqual(['↩ Back', 'Browse', AURORA.label, 'Priya Iyer'])

    // back via the path: a name goes back to that step (kept: not asked again)
    const calls = fetch.mock.calls.length
    fireEvent.click(within(path()).getByRole('button', { name: 'Priya Iyer' }))
    await waitFor(() => expect(nodeIds()[0]).toBe(PRIYA.id))
    expect(nodeIds()).toContain(PUMP.id)
    expect(fetch.mock.calls.length).toBe(calls)
  })

  it('a combination with no sales in the period says so - not an empty graph, not an error', async () => {
    const fetch = fakeFetch(pathReplies())
    renderAt('/graph', <GraphPage />)
    await intoPriya(fetch)
    vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 1000)
    dblclick(MOTOR.id)
    await waitFor(() => expect(nodeIds()).toEqual([MOTOR.id]))

    fireEvent.change(screen.getByLabelText('Period'), { target: { value: '2526' } })  // the same path for that year
    await waitFor(() => expect(cardOf(MOTOR.id)).toContain('No sales for this combination'))
    expect(fetch.mock.calls.map(([url]) => url)).toContain(pathUrl([AURORA.id, PRIYA.id, MOTOR.id], '2526'))
    expect(nodeIds()).toEqual([MOTOR.id])
    expect(cardOf(MOTOR.id)).not.toContain('INR')
    expect(within(panel()).getByRole('status')).toHaveTextContent(EMPTY_NOTE)
    expect(within(panel()).queryByText('Net sales')).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('"Open on its own" starts a new path from that card alone (its own links, not filtered)', async () => {
    const fetch = fakeFetch(pathReplies())
    renderAt('/graph', <GraphPage />)
    await intoPriya(fetch)

    click(MOTOR.id)
    fireEvent.click(await within(panel()).findByRole('button', { name: 'Open on its own' }))
    await waitFor(() => expect(nodeIds()[0]).toBe(MOTOR.id))
    expect(fetch.mock.calls.map(([url]) => url)).toContain(pathUrl([MOTOR.id]))
    expect(nodeIds()).toContain(AURORA.id)                                          // the motor's own customers again
    expect(within(path()).queryByRole('button', { name: AURORA.label })).not.toBeInTheDocument()
    expect(within(path()).queryByRole('button', { name: '↩ Back' })).not.toBeInTheDocument()
    expect(within(path()).getByText(MOTOR.label)).toHaveAttribute('aria-current', 'step')
  })

  it('"See all" lists the band within the whole path; a card picked there goes on with the path', async () => {
    const fetch = fakeFetch(pathReplies({
      [pathUrl([AURORA.id, PRIYA.id, PUMP.id])]: { body: { ...MOTOR_END, path: [AURORA, PRIYA, PUMP],
        node: { ...MOTOR_END.node, ...PUMP, path_state: 'end' } } },
    }))
    renderAt('/graph', <GraphPage />)
    await intoPriya(fetch)
    expect(extraIds()).toEqual(['all:product'])                                     // 2 of 40 drawn

    click('all:product')
    const products = await screen.findByRole('region', { name: 'Browse products' })
    expect(await within(products).findByText(PUMP.label)).toBeInTheDocument()
    expect(within(products).getByRole('heading')).toHaveTextContent(`Products of ${AURORA.label} › Priya Iyer`)
    expect(fetch.mock.calls.map(([url]) => url)).toContain(PRODUCTS_IN_PATH)

    fireEvent.click(within(products).getByRole('button', { name: /Trochoid pump TP-120/ }))
    await waitFor(() => expect(nodeIds()).toEqual([PUMP.id]))
    expect(fetch.mock.calls.map(([url]) => url)).toContain(pathUrl([AURORA.id, PRIYA.id, PUMP.id]))
    expect(within(path()).getAllByRole('button').map((b) => b.textContent).slice(0, 4))
      .toEqual(['↩ Back', 'Browse', AURORA.label, 'Priya Iyer'])
  })
})
