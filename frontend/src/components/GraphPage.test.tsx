// Knowledge graph: a search hit draws its tree (ECharts is a fake - jsdom has no canvas - so the tests check the
// option it gets), a click fills the side panel, a double-click goes into a card and a double-click on the top card
// goes back, Similar customers, the FY filter asks again, Reset, the 150-node cap, the option itself (09-Dec: the
// tree - the top card in its own type's colour, the bands in their order, "+N more" / "See all", the org-chart
// lines), the zoom buttons, Browse (the start page, a list, its filter and "Show more", "See all"), friendly errors.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { readColours } from '../charts/chartOption'
import { cardRect, overlaps } from '../charts/graphLayout'
import {
  BAND_LIMIT, BAND_LIMIT_NARROW, MAX_SIZE, MIN_SCALE, MIN_SIZE, bandsOf, buildGraphOption, edgeWidth, nodeSize, planTree,
} from '../charts/graphOption'
import { TYPE_ICONS } from '../charts/graphLook'
import { PageHelpProvider } from '../pageHelp'
import { parseRoute } from '../router'
import { charts, lastChart } from '../test/fakeEcharts'
import { type Replies, callsTo, fakeFetch as fakeFetchOnly } from '../test/fakeFetch'
import { lifecycleUrl, pathUrl, withPaths } from '../test/graphPaths'
import { ASHA, renderAt } from '../test/render'
import { sseStream } from '../test/sseStream'
import type { GraphEdge, GraphLifecycleReply, GraphNode, GraphNodeReply, GraphSimilarReply } from '../types'
import GraphPage, { AT_MAX, MAX_HITS, SEARCH_HINT } from './GraphPage'
import PageHelpWidget from './PageHelpWidget'
import { EMPTY_GRAPH, LOOK_COLOURS, LOOK_ORDER, TYPE_COLOURS, mergeGraph } from './graphData'

// 10-Dec: every tree is a path (GET /api/graph/path): each one-node reply is served as its one-step path too.
// 17-Dec: the page is the guided chain (GET /api/graph/lifecycle): a chain the test does not give is its last
// step's card alone (named by its key), so any hit or Browse card opens.
const fakeFetch = (replies: Replies) => {
  const all = withPaths(replies)
  const fetch = fakeFetchOnly(all)
  const given = fetch.getMockImplementation()!
  fetch.mockImplementation(async (url: string, init?: RequestInit) => {
    if (!(url in all) && url.startsWith('/api/graph/lifecycle?')) {
      const steps = new URLSearchParams(url.slice(url.indexOf('?'))).getAll('step')
      const [type, ...key] = steps[steps.length - 1].split(':')
      const top = node(type as GraphNode['type'], key.join(':'), key.join(':'), null)
      return new Response(JSON.stringify(chain([top], 'RFQS', [], { next_band: null, groups: [] })),
        { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
    return given(url, init)
  })
  return fetch
}

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))

afterEach(() => { charts.length = 0 })

function node(type: GraphNode['type'], key: string, label: string, amount: number | null, extra: Partial<GraphNode> = {}): GraphNode {
  const names = { customer: 'Customer', product: 'Product', category: 'Category', sales_person: 'Sales person',
    state: 'State / country', sale_type: 'Sale type', document: 'Document', item: 'Item', supplier: 'Supplier',
    rfq: 'RFQ', plan: 'Planned build', shipment: 'Shipment', serial: 'Serial', ticket: 'Service ticket', claim: 'Warranty claim',
    visit: 'Service visit' }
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

// 17-Dec: the page is the guided chain - a hit opens GET /api/graph/lifecycle: the top card and only its next band
const RFQ_A = node('rfq', 'RFQ-2425-000101', 'RFQ-2425-000101', null, { sub: 'Won · 2 lines · INR 4,20,000', simulated: true, stage: 'rfq' })
const RFQ_B = node('rfq', 'RFQ-2425-000102', 'RFQ-2425-000102', null, { sub: 'Lost (Price)', simulated: true, stage: 'rfq' })
const ROTOR = node('item', 'MC-ROTOR-01', 'MC-ROTOR-01', null, { sub: 'Machined component', simulated: true, item_type: 'Machined component' })
function chain(path: GraphNode[], band: string, cards: GraphNode[], extra: Partial<GraphLifecycleReply> = {}): GraphLifecycleReply {
  const top = path[path.length - 1]
  return {
    mode: 'lifecycle', node: top, path, period: PERIOD, neighbours: cards, state: 'open', notes: [],
    edges: cards.map((card) => ({ id: `${top.id}|${band}|${card.id}`, source: top.id, target: card.id, type: band, simulated: true })),
    groups: [{ edge: band, band, type: cards[0]?.type ?? 'rfq', shown: cards.length, total: cards.length, simulated: true }],
    stage_index: 1, stages: [], next_band: band, reason: null, top_facts: [], ...extra,
  }
}
const AURORA_CHAIN = chain([AURORA], 'RFQS', [RFQ_A, RFQ_B])
const MOTOR_CHAIN = chain([MOTOR], 'BOM_PARTS', [ROTOR])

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
    [lifecycleUrl([AURORA.id])]: { body: AURORA_CHAIN },
    [lifecycleUrl([MOTOR.id])]: { body: MOTOR_CHAIN },
    [lifecycleUrl(['customer:32'])]: { body: chain([node('customer', '32', 'Aurora Fluid Power Limited', null)], 'RFQS', [RFQ_B]) },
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

  it('a search hit opens the chain at its stage: the top card and only its next band, the steps in the address', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/graph', <GraphPage />)

    fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'A' } })  // 1 letter: no search yet
    const chart = await drawAurora()
    expect(fetch.mock.calls.some(([url]) => String(url).includes('q=A&') || String(url).endsWith('q=A'))).toBe(false)
    expect(fetch.mock.calls.map(([url]) => String(url))).toContain(lifecycleUrl([AURORA.id]))
    expect(fetch.mock.calls.some(([url]) => String(url).startsWith('/api/graph/path'))).toBe(false) // never the all-bands tree
    expect(new URLSearchParams(window.location.search).getAll('step')).toEqual([AURORA.id])

    expect(chart.option!.series[0].layout).toBe('none')
    expect(nodeIds()).toEqual([AURORA.id, RFQ_A.id, RFQ_B.id])                        // only its RFQs
    const [top, ...cards] = seriesData()
    expect(top.id).toBe(AURORA.id)
    for (const card of cards) expect(card.y, card.id).toBeGreaterThan(top.y)
    expect(seriesData().filter((n) => n.id.startsWith('cap:')).map((n) => (n as unknown as { name: string }).name)).toEqual(['RFQs · 2'])
    const panel = screen.getByRole('complementary', { name: 'Node details' })
    expect(within(panel).getByText('Aurora Hydraulics Private Limited')).toBeInTheDocument()
    expect(within(panel).getByRole('button', { name: RFQ_A.label })).toBeInTheDocument()   // the next band as a list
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
      [lifecycleUrl([AURORA.id])]: { status: 503, body: { detail: 'The SS Manufacturing data (MySQL) cannot be read right now - please try again in a minute.' } },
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
    fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    const box = screen.getByRole('combobox', { name: 'Search' })
    fireEvent.change(box, { target: { value: 'Aurora' } })
    await screen.findByRole('option', { name: /Aurora Fluid Power/ })

    fireEvent.keyDown(box, { key: 'ArrowDown' })
    fireEvent.keyDown(box, { key: 'Enter' })

    await waitFor(() => expect(nodeIds()).toEqual(['customer:32', RFQ_B.id]))
  })

  it('17-Dec: the search leaves out a card with no bill of materials (has_bom: false, or the server says so)', async () => {
    const GCI = node('product', '700', 'GCI VT-380', 800000, { has_bom: false })
    const SPARE = node('product', '701', 'Aurora spare kit', 500000)
    const ROTORS = node('category', 'Trochoid pumps', 'Trochoid pumps', 900000)
    const fetch = fakeFetch(replies({
      [SEARCH_URL]: { body: { q: 'Aurora', results: [AURORA, GCI, SPARE, ROTORS] } },
      [`/api/graph/lifecycle/has_bom?id=${encodeURIComponent(AURORA.id)}&id=product%3A701&id=${encodeURIComponent(ROTORS.id).replace(/%20/g, '+')}`]:
        { body: { has_bom: { [AURORA.id]: true, 'product:701': false, [ROTORS.id]: true } } },
    }))
    renderAt('/graph', <GraphPage />)
    fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'Aurora' } })
    await waitFor(() => expect(within(screen.getByRole('listbox', { name: 'Matching nodes' })).getAllByRole('option')
      .map((o) => o.textContent)).toEqual([expect.stringContaining('Aurora Hydraulics'), expect.stringContaining('Trochoid pumps')]))
    expect(fetch.mock.calls.filter(([url]) => String(url).includes('has_bom'))).toHaveLength(1) // GCI (false) is not asked about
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
    const colours = LOOK_ORDER.map((look) => LOOK_COLOURS[look])
    expect(new Set(colours).size).toBe(LOOK_ORDER.length)
    expect(TYPE_COLOURS).toEqual({ customer: '#2563EB', product: '#16A34A', category: '#F97316', sales_person: '#7C3AED',
      state: '#0D9488', sale_type: '#DB2777', document: '#64748B', item: '#78716C', supplier: '#0891B2',
      rfq: '#818CF8', plan: '#D946EF', shipment: '#4D7C0F', serial: '#0369A1', ticket: '#86198F', claim: '#C2410C', // 17-Dec: the lifecycle
      visit: '#5F4B8B' }) // 18-Dec: the service visit
    const option = build(tree(MOTOR, [AURORA, HYDRAULIC, CATALOGUE]))
    expect(option.legend[0].data.map((one: any) => one.name)).toEqual(['Customer', 'Product', 'Category', 'Document'])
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
    // 17-Dec: a click on a card of the chain goes on; a service ticket (the end of the chain) is only marked
    const TICKET = node('ticket', 'TKT-01', 'TKT-01', null, { simulated: true })
    const TICKET2 = node('ticket', 'TKT-02', 'TKT-02', null, { simulated: true })
    fakeFetch(replies({ [lifecycleUrl([AURORA.id])]: { body: chain([AURORA], 'SERVICE', [TICKET, TICKET2]) } }))
    renderAt('/graph', <GraphPage />)
    const chart = await drawAurora()
    Object.assign(chart, { getOption: () => ({ series: [{ zoom: 1.5, center: [10, 20] }] }) })
    const before = seriesData().map((n) => [n.x, n.y])

    click(TICKET.id)
    await waitFor(() => expect(cardOf(TICKET.id)).toContain('stroke-width="2"'))
    const series = chart.option!.series[0]
    expect(series.zoom).toBe(1.5)                                                    // the view stays as the user left it
    expect(series.center).toEqual([10, 20])
    expect(seriesData().map((n) => [n.x, n.y])).toEqual(before)
  })

  it('the box grows with the tree (up to a limit); "+N more" opens a band here and "Show fewer" folds it', async () => {
    const rfqs = Array.from({ length: 20 }, (_, i) => node('rfq', `RFQ-${100 + i}`, `RFQ-${100 + i}`, null, { simulated: true }))
    fakeFetch(replies({ [lifecycleUrl([AURORA.id])]: { body: chain([AURORA], 'RFQS', rfqs) } }))
    renderAt('/graph', <GraphPage />)
    await drawAurora()
    const height = () => Number.parseInt((document.querySelector('.echart') as HTMLElement).style.height, 10)
    expect(nodeIds()).toHaveLength(1 + BAND_LIMIT)
    expect(extraIds()).toEqual(['more:RFQS'])                                        // never "See all" in the chain
    const folded = height()

    click('more:RFQS')
    await waitFor(() => expect(nodeIds()).toHaveLength(21))
    expect(extraIds()).toEqual(['less:RFQS'])
    expect(height()).toBeGreaterThanOrEqual(folded)
    expect(height()).toBeLessThanOrEqual(1000)
    expect(screen.getByRole('complementary', { name: 'Node details' })).toHaveTextContent('Aurora Hydraulics') // the panel stays

    click('less:RFQS')
    await waitFor(() => expect(nodeIds()).toHaveLength(1 + BAND_LIMIT))
    dblclick('more:RFQS')                                                         // a double-click on it goes nowhere
    await new Promise((done) => setTimeout(done, 20))
    expect(screen.getByRole('navigation', { name: 'Path' })).not.toHaveTextContent('more')
  })
})

describe('GraphPage remembers the chain (04-Nov: "if I move to another page it is gone")', () => {
  it('/graph from the menu opens the same chain again after leaving the page, without asking again', async () => {
    const fetch = fakeFetch(replies())
    const first = renderAt('/graph', <GraphPage />)
    await drawAurora()
    const shown = nodeIds()
    const calls = fetch.mock.calls.length
    expect(JSON.parse(window.sessionStorage.getItem('mi.graphGuided')!)).toEqual([AURORA.id])

    first.unmount()                                                                  // to another page ...
    renderAt('/graph', <GraphPage />)                                                // ... and back by the menu

    await waitFor(() => expect(nodeIds()).toEqual(shown))
    expect(new URLSearchParams(window.location.search).getAll('step')).toEqual([AURORA.id])
    expect(fetch.mock.calls.length).toBe(calls)                                      // nothing asked again
  })

  it('Reset leaves the chain: the Browse start page, and /graph does not bring it back', async () => {
    fakeFetch(replies())
    const first = renderAt('/graph', <GraphPage />)
    await drawAurora()
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
    expect(screen.getByText('Browse the data')).toBeInTheDocument()
    await waitFor(() => expect(window.sessionStorage.getItem('mi.graphGuided')).toBeNull())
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
    expect(window.sessionStorage.getItem('mi.graphGuided')).not.toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))   // the round badge in the top bar
    fireEvent.click(await screen.findByRole('button', { name: /sign out|log out/i }))
    await waitFor(() => expect(window.sessionStorage.getItem('mi.graphGuided')).toBeNull())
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
    click(RFQ_A.id)                                                               // one click: its details, the path stays
    expect(nodeIds()[0]).toBe(AURORA.id)
    dblclick(RFQ_A.id)                                                            // a double-click: going in still works
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ_A.id))
    expect(screen.getByRole('dialog', { name: 'Knowledge graph, full screen' })).toBeInTheDocument()

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(chartHeight()).toBe('580px')

    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))
    fireEvent.click(screen.getByRole('button', { name: 'Exit full screen' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

// 19-Dec owner: "when I gave full screen that bot going hide - don't hide, stay on that page only": the page
// assistant is drawn inside the full-screen layer (the page's own, and the browser's own full screen), with its
// conversation, and the page still tells it the path and the selected card
describe('GraphPage full screen keeps the page assistant (19-Dec)', () => {
  const HELP_START = '/api/page-help/start'
  const HELP_ASK = '/api/page-help/ask'
  const HELP_SUGGEST = '/api/page-help/suggest' // 19-Dec: the chips are the AI's (the greeting has none)
  const helpReplies = () => replies({
    [HELP_START]: { body: { greeting: 'This is the chain of Aurora Hydraulics.', suggestions: [] } },
    [HELP_SUGGEST]: { body: { suggestions: ['Which RFQ was won?'] } },
    [HELP_ASK]: { body: { answer: 'The first RFQ was won.', mode: 'page', suggestions: [], chat_id: null, question_id: null,
      link: null, rows_preview: null, tokens: 10, error: null } },
  })
  const withAssistant = () => renderAt('/graph', (
    <PageHelpProvider user="asha"><GraphPage /><PageHelpWidget me={ASHA} title="Knowledge graph" /></PageHelpProvider>
  ))
  const robot = () => screen.getByRole('button', { name: 'Ask about this page' })
  const helpPanel = () => screen.queryByRole('dialog', { name: 'Page assistant' })
  const fullLayer = () => screen.queryByRole('dialog', { name: 'Knowledge graph, full screen' })
  const question = () => screen.getByRole('textbox', { name: 'Your question about this page' }) as HTMLTextAreaElement

  let shown: Element | null = null // document.fullscreenElement (jsdom has no Fullscreen API)
  afterEach(() => {
    shown = null
    delete (document as { fullscreenElement?: unknown }).fullscreenElement
    delete (HTMLElement.prototype as { requestFullscreen?: unknown }).requestFullscreen
    delete (document as { exitFullscreen?: unknown }).exitFullscreen
    window.sessionStorage.clear()
  })

  it('the page\'s own full screen (the browser refuses its own): the assistant is inside it, asks about the selected card; Escape closes the panel first', async () => {
    const fetch = fakeFetch(helpReplies())
    withAssistant()
    await drawAurora()
    fireEvent.click(robot())
    expect(await screen.findByText('This is the chain of Aurora Hydraulics.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))
    expect(fullLayer()).toHaveClass('full', 'z-[1000]')
    expect(fullLayer()).toContainElement(robot())                    // on top of the layer, not hidden under it
    expect(fullLayer()).toContainElement(helpPanel())
    expect(screen.getByText('This is the chain of Aurora Hydraulics.')).toBeInTheDocument()

    act(() => click(RFQ_A.id))                                       // one click in full screen: its details
    fireEvent.change(question(), { target: { value: 'Was this RFQ won?' } })
    fireEvent.keyDown(question(), { key: 'Enter' })
    expect(await screen.findByText('The first RFQ was won.')).toBeInTheDocument()
    const body = callsTo(fetch, HELP_ASK)[0]
    expect(body).toMatchObject({ page: 'graph', question: 'Was this RFQ won?' })
    expect(body.context.selection.path).toEqual([AURORA.label])     // the page still tells what is on screen
    expect(body.context.selection.selected_card.name).toBe(RFQ_A.label)

    fireEvent.keyDown(question(), { key: 'Escape' })                 // the first Escape: only the panel
    expect(helpPanel()).not.toBeInTheDocument()
    expect(fullLayer()).toBeInTheDocument()
    expect(fullLayer()).toContainElement(robot())
    fireEvent.keyDown(window, { key: 'Escape' })                     // the next one: out of full screen
    expect(fullLayer()).not.toBeInTheDocument()
    expect(robot().closest('.graph-layout')).toBeNull()              // back in its own place
    fireEvent.click(robot())
    expect(screen.getByText('The first RFQ was won.')).toBeInTheDocument() // the conversation stays
  })

  // 19-Dec owner: "when I start a conversation the questions are not going ... follow-up questions are not coming"
  it('a selected RFQ card: a chip, then the follow-up chips and Enter ask again over the stream - in full screen and after it', async () => {
    const HELP_STREAM = '/api/page-help/ask/stream'
    const streams = [sseStream(), sseStream(), sseStream()]
    let next = 0
    const done = (answer: string, suggestions: string[]) => ({ type: 'done', answer, mode: 'page', suggestions,
      chat_id: null, question_id: null, link: null, rows_preview: null, tokens: 10, error: null })
    const fetch = fakeFetch({ ...helpReplies(), [HELP_STREAM]: () => streams[next++].reply })
    withAssistant()
    await drawAurora()
    act(() => click(RFQ_A.id))                                       // one click: the RFQ card is selected
    fireEvent.click(robot())
    fireEvent.click(await screen.findByRole('button', { name: 'Which RFQ was won?' }))
    await waitFor(() => expect(callsTo(fetch, HELP_STREAM)).toHaveLength(1))
    expect(callsTo(fetch, HELP_STREAM)[0].context.selection.selected_card.name).toBe(RFQ_A.label)
    streams[0].send({ type: 'token', text: 'The first RFQ was won.' },
      done('The first RFQ was won.', ['What is the win rate for this customer?', 'How many RFQs are open overall?']))
    const follow = await screen.findByRole('button', { name: 'How many RFQs are open overall?' })

    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))   // the chips move with the panel
    expect(fullLayer()).toContainElement(screen.getByRole('button', { name: 'How many RFQs are open overall?' }))
    fireEvent.click(screen.getByRole('button', { name: 'How many RFQs are open overall?' }))
    await waitFor(() => expect(callsTo(fetch, HELP_STREAM)).toHaveLength(2))
    expect(callsTo(fetch, HELP_STREAM)[1].question).toBe('How many RFQs are open overall?')
    expect(follow).not.toBeInTheDocument()
    streams[1].send(done('12 RFQs are open.', ['Show RFQs by month']))
    expect(await screen.findByRole('button', { name: 'Show RFQs by month' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Exit full screen' }))
    expect(fullLayer()).not.toBeInTheDocument()
    fireEvent.change(question(), { target: { value: 'And the lost ones?' } })
    fireEvent.keyDown(question(), { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, HELP_STREAM)).toHaveLength(3))
    streams[2].send(done('Two were lost.', []))
    expect(await screen.findByText('Two were lost.')).toBeInTheDocument()
    expect(callsTo(fetch, HELP_ASK)).toHaveLength(0)
  })

  it('the browser\'s own full screen: the assistant moves into it and back with the open panel and the typed question', async () => {
    Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => shown })
    const change = () => document.dispatchEvent(new Event('fullscreenchange'))
    const enter = vi.fn(function (this: HTMLElement) { shown = this; change(); return Promise.resolve() })
    HTMLElement.prototype.requestFullscreen = enter
    document.exitFullscreen = vi.fn(() => { shown = null; change(); return Promise.resolve() })
    fakeFetch(helpReplies())
    withAssistant()
    await drawAurora()
    fireEvent.click(robot())
    expect(await screen.findByText('This is the chain of Aurora Hydraulics.')).toBeInTheDocument()
    fireEvent.change(question(), { target: { value: 'Which RFQ' } })

    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))
    expect(enter).toHaveBeenCalledTimes(1)
    expect(shown).toBe(fullLayer())
    expect(shown).toContainElement(robot())
    expect(shown).toContainElement(helpPanel())
    expect(question().value).toBe('Which RFQ')
    expect(screen.getByText('This is the chain of Aurora Hydraulics.')).toBeInTheDocument()

    act(() => { shown = null; change() })                            // the browser's own Escape
    expect(fullLayer()).not.toBeInTheDocument()
    expect(robot().closest('.graph-layout')).toBeNull()
    expect(helpPanel()).toBeInTheDocument()
    expect(question().value).toBe('Which RFQ')
    expect(screen.getByText('This is the chain of Aurora Hydraulics.')).toBeInTheDocument()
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

  it('a card opens its chain; the path starts "Browse"; Browse brings the start page back, and the chain', async () => {
    const C05 = node('customer', '105', 'Customer 05', 999995)
    fakeFetch(browseReplies({ [lifecycleUrl([C05.id])]: { body: chain([C05], 'RFQS', [RFQ_A]) } }))
    renderAt('/graph', <GraphPage />)
    fireEvent.click(await within(start()).findByRole('button', { name: /^Customers/ }))
    fireEvent.click(await within(list()).findByRole('button', { name: /Customer 05/ }))

    await waitFor(() => expect(lastChart()?.types()).toEqual(['graph']))
    expect(nodeIds()).toEqual(['customer:105', RFQ_A.id])
    const path = screen.getByRole('navigation', { name: 'Path' })
    expect(within(path).getByRole('list').textContent).toBe('BrowseCustomer 05')

    fireEvent.click(within(path).getByRole('button', { name: 'Browse' }))             // the start page
    expect(start()).toBeInTheDocument()
    fireEvent.click(within(start()).getByRole('button', { name: /Back to Customer 05/ }))
    expect(screen.getByRole('navigation', { name: 'Path' })).toBeInTheDocument()     // the chain as it was left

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

