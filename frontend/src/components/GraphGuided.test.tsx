// Knowledge graph, the guided chain (17-Dec; Vishnu: "click a customer -> only its RFQs; click an RFQ -> only its
// sales person; ... -> shipment -> service / warranty - only what is related to all the steps before"; then "no new
// mode - the existing page"; "only where a BOM is available"): the /graph page itself - a search hit or a Browse card
// of any type opens the chain at its own stage, each click asks GET /api/graph/lifecycle with ALL the steps, only the
// one next band is drawn, the stepper of the reply's stages (a done pill goes back), the breadcrumb, the address
// (/graph?step=...; an old ?mode=lifecycle too) with Back, the top card's facts (no source tag), the planned vs
// actual table, the reason card instead of an empty graph, a server error, a long band's "Find in this list" and
// "Show more", Browse cards with no BOM left out, and 3D in the lifecycle's layers. ECharts and 3d-force-graph are
// fakes (jsdom has no canvas / WebGL): the tests read what they are given.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { Group } from 'three'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { guidedLayers, layersOf } from '../charts/graphLayers'
import { parseRoute } from '../router'
import { charts, lastChart } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import type { GraphEdge, GraphLifecycleReply, GraphNode } from '../types'
import GraphPage from './GraphPage'
import { PageHelpProvider, usePageHelpStore } from '../pageHelp'
import { linkWords } from '../charts/graphLook'
import {
  EDGE_NAMES, FULL_CHAIN, FULL_CHAIN_TITLE, GUIDED_AGAIN, GUIDED_STAGES, TYPE_COLOURS, TYPE_NAMES, guidedAddress, guidedGraph, guidedPills,
  guidedSourceTag, guidedTotals, isEndCard,
} from './graphData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))
vi.mock('3d-force-graph', () => import('../test/fakeForceGraph'))

let webgl = true
// a 2D canvas that draws nothing (the 3D view's names and rings are drawn on small canvases)
const paint = new Proxy({ measureText: () => ({ width: 60 }) } as Record<string, unknown>, {
  get: (target, name) => (name in target ? target[name as string] : () => {}),
  set: () => true,
})

beforeEach(() => {
  webgl = true
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(((kind: string) =>
    (kind === '2d' ? paint : webgl && kind.startsWith('webgl') ? { getExtension: () => ({ loseContext: () => {} }) } : null)) as never)
})
afterEach(() => {
  charts.length = 0
  graphs.length = 0
})

function node(type: GraphNode['type'], key: string, label: string, extra: Partial<GraphNode> = {}): GraphNode {
  return { id: `${type}:${key}`, type, type_name: TYPE_NAMES[type], key, label, sub: '', amount: null, amount_text: '', ...extra }
}

const SAKURA = node('customer', '14', 'Sakura Pumps', { sub: 'Pune, Maharashtra', stage: 'customer' })
const OTHER = node('customer', '15', 'Other Hydraulics')
// 18-Dec: full_chain - the won RFQ reached a shipped pump (its chain goes on to shipment and service); the lost one not
const RFQ = node('rfq', 'RFQ-2425-002078', 'RFQ-2425-002078', { sub: 'Won · 3 lines · INR 4,20,000 · 09-May-2024', simulated: true, stage: 'rfq',
  full_chain: true })
const LOST = node('rfq', 'RFQ-2425-002099', 'RFQ-2425-002099', { sub: 'Lost (Price)', simulated: true, stage: 'rfq', full_chain: false })
const REKHA = node('sales_person', '7', 'Rekha Pillai', { stage: 'sales', simulated: true })
const TROCHOID = node('category', 'Trochoid pumps', 'Trochoid pumps', { sub: '2 products on this RFQ', stage: 'product', simulated: true })
const GEAR = node('category', 'Gear pumps', 'Gear pumps', { stage: 'product', simulated: true })
const PUMP = node('product', '879', 'TP-120 trochoid pump', { sub: 'FG00849 · qty 10 · Won', stage: 'product', simulated: true })
const ROTOR = node('item', 'MC-TPRT-RM0008', 'MC-TPRT-RM0008', { sub: 'Machined component · 1 per pump · Make', simulated: true,
  stage: 'bom', item_type: 'Machined component' })
const SEAL = node('item', 'PP-SEAL-22', 'PP-SEAL-22', { sub: 'Purchased part · 2 per pump · Buy', simulated: true, stage: 'bom',
  item_type: 'Purchased part' })
const BAR = node('item', 'RM0008', 'RM0008', { sub: 'Raw stock · steel bar', simulated: true, stage: 'bom', item_type: 'Raw stock' })
const PLAN_FACTS = [{ label: 'Quantity', planned: '10', actual: '10' }, { label: 'Finish', planned: '20-May-2024', actual: '23-May-2024' }]
const PRE = node('plan', 'PO-TP-0001', 'PO-TP-0001', { sub: 'planned 10 · finish 20-May-2024', simulated: true, stage: 'plan',
  plan_facts: PLAN_FACTS })
const SHIP = node('shipment', 'SHP-00246', 'SHP-00246', { sub: '10 pumps · 25-May-2024', simulated: true, stage: 'shipment' })
const TICKET = node('ticket', 'TKT-00013', 'TKT-00013', { sub: 'Leak · in warranty', simulated: true, stage: 'service' })
const CLAIM = node('claim', 'CLM-00003', 'CLM-00003', { sub: 'Accepted · INR 3,400', simulated: true, stage: 'warranty' })
// 18-Dec: a service visit - the end of the chain with the tickets and claims; its record comes as facts
const VISIT_FACTS = [
  { label: 'Visit type', value: 'Preventive maintenance', source: 'simulated' },
  { label: 'Engineer', value: 'Service engineer 07', source: 'simulated' },
  { label: 'Running hours', value: '1,450', source: 'simulated' },
  { label: 'Invoice', value: 'SSMI/D/2425/88', source: 'real' },
]
const VISIT = node('visit', 'SV-0000002', 'Preventive maintenance · 15-Dec-2024', { simulated: true, stage: 'service',
  sub: 'SV-0000002 · Done · Adjusted · Service engineer 07 · 1,450 running hours · In warranty', facts: VISIT_FACTS })
// the shipment step's facts: delivery, payment, warranty, visits, complaints - the end is never empty
const SHIP_FACTS = [
  { label: 'Delivery', value: 'Delivered 2 days late', source: 'simulated' },
  { label: 'Invoice payment', value: 'Paid late by 12 days (01-Aug-2024)', source: 'simulated' },
  { label: 'Warranty ends', value: '25-Nov-2025 (18 months from delivery, ended)', source: 'simulated' },
  { label: 'Service visits', value: '3 done · 1 scheduled', source: 'simulated' },
  { label: 'Complaints', value: '1 service ticket (0 open)', source: 'simulated' },
]

const PERIOD = { fy: '', label: 'All data up to today', from: '01-Apr-2024', to: '17-Dec-2026', so_far: true, text: 'All data' }
const stagesAt = (at: number) => GUIDED_STAGES.map((title, i) => ({ key: `s${i + 1}`, title, done: i < at - 1, current: i === at - 1 }))

/** A guided reply: the top card (the last of path), the cards of its next band (and any extra neighbours / edges). */
function reply(path: GraphNode[], band: string | null, cards: GraphNode[], extra: Partial<GraphLifecycleReply> = {}): GraphLifecycleReply {
  const top = path[path.length - 1]
  const edges: GraphEdge[] = cards.map((card) => ({ id: `${top.id}|${band}|${card.id}`, source: top.id, target: card.id, type: band ?? '', simulated: true }))
  return {
    mode: 'lifecycle', node: top, path, period: PERIOD, neighbours: cards, edges, notes: [], state: 'open',
    groups: band ? [{ edge: band, band, type: cards[0]?.type ?? 'rfq', shown: cards.length, total: cards.length, simulated: true }] : [],
    stage_index: path.length, stages: stagesAt(path.length), next_band: band, reason: null, top_facts: [], ...extra,
  }
}

const url = (steps: GraphNode[]) => {
  const search = new URLSearchParams()
  for (const step of steps) search.append('step', step.id)
  return `/api/graph/lifecycle?${search.toString()}`
}

const SAKURA_FACTS = [
  { label: 'RFQs won / lost', value: '18 / 27', source: 'simulated' },
  { label: 'Net sales', value: 'INR 25,00,000', source: 'real' },
]
const CHAIN = [SAKURA, RFQ, REKHA, TROCHOID, PUMP, ROTOR, BAR, PRE, PRE, SHIP]
const R = {
  // the customer: its RFQs (won first); the reply also sends a step-less extra neighbour that is not in the band
  customer: reply([SAKURA], 'RFQS', [RFQ, LOST], { top_facts: SAKURA_FACTS }),
  // the RFQ: its sales person only - the reply sends the customer again as a neighbour (a step: never drawn)
  rfq: reply([SAKURA, RFQ], 'QUOTED_BY', [REKHA], { neighbours: [SAKURA, REKHA],
    edges: [{ id: 'up', source: SAKURA.id, target: RFQ.id, type: 'RFQ_FROM' }, { id: 'q', source: RFQ.id, target: REKHA.id, type: 'QUOTED_BY' }] }),
  sales: reply([SAKURA, RFQ, REKHA], 'CATEGORIES', [TROCHOID, GEAR]),
  category: reply([SAKURA, RFQ, REKHA, TROCHOID], 'PRODUCTS', [PUMP]),
  product: reply([SAKURA, RFQ, REKHA, TROCHOID, PUMP], 'BOM_PARTS', [ROTOR, SEAL]),
  part: reply([SAKURA, RFQ, REKHA, TROCHOID, PUMP, ROTOR], 'RAW_MATERIAL', [BAR]),
  raw: reply([SAKURA, RFQ, REKHA, TROCHOID, PUMP, ROTOR, BAR], 'PRE_PLAN', [PRE]),
  preplan: reply([SAKURA, RFQ, REKHA, TROCHOID, PUMP, ROTOR, BAR, PRE], 'ACTUAL', [PRE],
    { top_facts: [{ label: 'Planned finish', value: '20-May-2024', source: 'planned' }] }),
  // pre-plan -> actual: the same order seen twice (step 8 and step 9) - the reply's path has it twice
  actual: reply(CHAIN.slice(0, 9), 'SHIPMENTS', [SHIP]),
  // the end: the after-sale records, newest first - a visit's link is VISITED (drawn in the same band)
  shipment: reply(CHAIN, 'SERVICE', [VISIT, TICKET, CLAIM], { top_facts: SHIP_FACTS, edges: [
    { id: 'v', source: SHIP.id, target: VISIT.id, type: 'VISITED', simulated: true },
    { id: 't', source: SHIP.id, target: TICKET.id, type: 'SERVICE', simulated: true },
    { id: 'c', source: SHIP.id, target: CLAIM.id, type: 'SERVICE', simulated: true }] }),
}

function replies(extra: Replies = {}): Replies {
  return {
    '/api/graph/search?q=Sak': { body: { q: 'Sak', results: [SAKURA, node('product', '1', 'Sakura pump spare')] } },
    '/api/graph/types': { body: { period: PERIOD, types: [] } },
    [url([SAKURA])]: { body: R.customer },
    [url([SAKURA, RFQ])]: { body: R.rfq },
    [url([SAKURA, RFQ, REKHA])]: { body: R.sales },
    [url([SAKURA, RFQ, REKHA, TROCHOID])]: { body: R.category },
    [url(CHAIN.slice(0, 5))]: { body: R.product },
    [url(CHAIN.slice(0, 6))]: { body: R.part },
    [url(CHAIN.slice(0, 7))]: { body: R.raw },
    [url(CHAIN.slice(0, 8))]: { body: R.preplan },
    [url(CHAIN.slice(0, 9))]: { body: R.actual },
    [url(CHAIN)]: { body: R.shipment },
    ...extra,
  }
}

// a card's picture as SVG text (a selected card is drawn with a 2 px border)
const svg = (symbol: string) => decodeURIComponent(symbol.slice(symbol.indexOf(',') + 1))
const handler = (name: string) => lastChart().on.mock.calls.find(([event]) => event === name)![1] as (p: unknown) => void
const seriesData = () => lastChart().option!.series[0].data as { id: string; name: string }[]
const nodeIds = () => seriesData().map((n) => n.id).filter((id) => !/^(j|cap|more|less|all):/.test(id))
const captions = () => seriesData().filter((n) => n.id.startsWith('cap:')).map((n) => n.name)
const click = (id: string) => act(() => handler('click')({ dataType: 'node', data: { id } }))
const dblclick = (id: string) => act(() => handler('dblclick')({ dataType: 'node', data: { id } }))
const panel = () => screen.getByRole('complementary', { name: 'Node details' })
const details = () => within(panel()).getByRole('region', { name: 'Card details' })
const path = () => screen.getByRole('navigation', { name: 'Path' })
const stepper = () => screen.getByRole('navigation', { name: 'Lifecycle stages' })
const asked = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.map(([u]) => String(u))
const lifecycleCalls = (fetch: ReturnType<typeof fakeFetch>) => asked(fetch).filter((u) => u.startsWith('/api/graph/lifecycle?'))
const stepsInAddress = () => new URLSearchParams(window.location.search).getAll('step')

/** 18-Dec: a double-click on a card of the band (as ECharts sends it: click, click, dblclick) goes inside - waits
 *  until it is the top card. */
async function into(id: string) {
  click(id)
  click(id)
  dblclick(id)
  await waitFor(() => expect(nodeIds()[0]).toBe(id))
}

describe('the parts of the guided chain', () => {
  it('reads the address: the steps (an old ?mode=lifecycle address the same); none: the Browse start page', () => {
    expect(parseRoute('/graph')).toEqual({ kind: 'graph' })
    expect(parseRoute('/graph', '?mode=lifecycle')).toEqual({ kind: 'graph' })
    expect(parseRoute('/graph', '?step=customer:14')).toEqual({ kind: 'graph', steps: [SAKURA.id] })
    expect(parseRoute('/graph', `?mode=lifecycle&step=customer%3A14&step=${encodeURIComponent(RFQ.id)}`))
      .toEqual({ kind: 'graph', steps: [SAKURA.id, RFQ.id] })
    expect(guidedAddress([])).toBe('/graph')
    expect(guidedAddress([SAKURA.id, RFQ.id])).toBe('/graph?step=customer%3A14&step=rfq%3ARFQ-2425-002078')
  })

  it('draws the top card and only its next band: no path step, every card linked by the band', () => {
    // pre-plan -> actual: the same order in its own band is drawn as a copy, linked to it
    const again = guidedGraph({ ...R.preplan, edges: [{ id: 'self', source: PRE.id, target: PRE.id, type: 'ACTUAL' }] })
    expect(again.nodes.map((n) => n.id)).toEqual([PRE.id, `${PRE.id}${GUIDED_AGAIN}`])
    expect(again.edges.map((e) => [e.source, e.target, e.type])).toEqual([[PRE.id, `${PRE.id}${GUIDED_AGAIN}`, 'ACTUAL']])
    const drawn = guidedGraph(R.rfq)
    expect(drawn.nodes.map((n) => n.id)).toEqual([RFQ.id, REKHA.id])           // the customer (a step) is not drawn
    expect(drawn.edges).toEqual([expect.objectContaining({ source: RFQ.id, target: REKHA.id, type: 'QUOTED_BY' })])
    // a card sent without a link gets one; SERVICE is drawn as the after-sale band (a visit's VISITED link too)
    const loose = guidedGraph({ ...R.shipment, edges: [] })
    expect(loose.edges.map((e) => [e.source, e.target, e.type])).toEqual([[SHIP.id, VISIT.id, 'SERVICE_WARRANTY'],
      [SHIP.id, TICKET.id, 'SERVICE_WARRANTY'], [SHIP.id, CLAIM.id, 'SERVICE_WARRANTY']])
    expect(guidedGraph(R.shipment).edges.map((e) => e.type)).toEqual(Array(3).fill('SERVICE_WARRANTY'))
    expect(guidedTotals(R.shipment, 3)).toEqual({ SERVICE_WARRANTY: 3 })
    expect([isEndCard(VISIT), isEndCard(TICKET), isEndCard(CLAIM), isEndCard(SHIP)]).toEqual([true, true, true, false])
    expect([EDGE_NAMES.VISITED, linkWords('VISITED'), EDGE_NAMES.SERVICE_WARRANTY]).toEqual(['Visited', 'Visited', 'After-sale service'])
    expect(TYPE_COLOURS.visit).toBe('#5F4B8B')                                // its own colour, in the ticket's family
    expect(FULL_CHAIN_TITLE).toBe('This RFQ goes all the way to delivery and after-sale service')
    // a reason: the top card alone
    const lost = reply([SAKURA, LOST], null, [], { reason: { title: 'No order for this RFQ', text: 'Lost (Price)' } })
    expect(guidedGraph(lost)).toEqual({ nodes: [LOST], edges: [] })
    expect(guidedTotals(lost, 0)).toEqual({})
  })

  it('the stepper: done, current, next and later; the Customer to pick when nothing is chosen yet', () => {
    expect(guidedPills(null, 0).map((p) => p.state)).toEqual(['current', ...Array(9).fill('later')])
    expect(guidedPills(R.sales, 3).map((p) => p.state)).toEqual(['done', 'done', 'current', 'next', ...Array(6).fill('later')])
    expect(guidedPills(R.sales, 3).map((p) => p.title)).toEqual(GUIDED_STAGES)
    const lost = reply([SAKURA, LOST], null, [], { reason: { title: 'x', text: 'y' } })
    expect(guidedPills(lost, 2).map((p) => p.state)).toEqual(['done', 'current', ...Array(8).fill('later')])
    // 21-Dec owner: only a planned value is tagged - never where the data comes from
    expect([guidedSourceTag('real'), guidedSourceTag('planned'), guidedSourceTag('Planned'), guidedSourceTag('simulated'), guidedSourceTag('')])
      .toEqual(['', 'Planned', 'Planned', '', ''])
  })

  it('3D layers: a sales person over its categories is layered in the guided mode only', () => {
    const drawn = guidedGraph(R.sales)
    expect(layersOf(drawn)).toBeNull()                                           // Explore's rule: a sales graph has rings
    expect(guidedLayers(drawn)!.layers.map((layer) => layer.caption)).toEqual(['Customers & sales people', 'Categories & products'])
  })
})

describe('the Knowledge graph page is the guided chain (17-Dec)', () => {
  it('/graph is the Browse start page and the search (every type): no mode switch, no chain asked', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    expect(screen.queryByRole('group', { name: 'Graph mode' })).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Search' })).toBeInTheDocument()
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Lifecycle stages' })).not.toBeInTheDocument()
    expect(lifecycleCalls(fetch)).toEqual([])
  })

  it('a customer hit is step 1: only its RFQs are drawn, its facts as tiles', async () => {
    const fetch = fakeFetch(replies())
    renderAt('/graph', <GraphPage />)
    fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'Sak' } })
    fireEvent.click(await screen.findByRole('option', { name: /Sakura Pumps/ }))

    await waitFor(() => expect(lastChart()?.option).toBeTruthy())
    expect(asked(fetch)).toContain('/api/graph/search?q=Sak')
    expect(stepsInAddress()).toEqual([SAKURA.id])
    expect(lifecycleCalls(fetch)).toEqual([url([SAKURA])])
    expect(nodeIds()).toEqual([SAKURA.id, RFQ.id, LOST.id])
    expect(captions()).toEqual(['RFQs · 2'])
    const facts = within(panel()).getByRole('region', { name: 'Facts' })
    expect(within(facts).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['RFQs won / lost18 / 27', 'Net salesINR 25,00,000'])
    // 18-Dec owner: no "Demo data" / simulated / synthetic words in the panel, the drawing or its tooltips
    expect(panel().textContent).not.toMatch(/simulated|demo|synthetic/i)
    expect(JSON.stringify(lastChart().option)).not.toMatch(/simulated|demo|synthetic/i)
    expect(within(panel()).getByText('Stage 1 of 10 · Customer')).toBeInTheDocument()
    expect(within(path()).getByText(SAKURA.label)).toHaveAttribute('aria-current', 'step')
  })

  it('an RFQ that goes all the way to shipment and service is marked "Full chain" (only full_chain true)', async () => {
    // a third RFQ from an older reply: no full_chain at all - no mark
    const OLD = node('rfq', 'RFQ-2425-002100', 'RFQ-2425-002100', { sub: 'Won · 1 line', simulated: true, stage: 'rfq' })
    fakeFetch(replies({ [url([SAKURA])]: { body: reply([SAKURA], 'RFQS', [RFQ, LOST, OLD], { top_facts: SAKURA_FACTS }) } }))
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()).toEqual([SAKURA.id, RFQ.id, LOST.id, OLD.id]))
    const list = within(panel()).getByRole('region', { name: /RFQs/ })
    const rows = within(list).getAllByRole('listitem')
    expect(rows.map((li) => within(li).getByRole('button').textContent)).toEqual([RFQ.label, LOST.label, OLD.label])
    const marks = rows.map((li) => within(li).queryByText(FULL_CHAIN))
    expect(marks[0]).toHaveAttribute('title', FULL_CHAIN_TITLE)
    expect(marks.slice(1)).toEqual([null, null])
    // the tooltip of the drawn card says it too (2D; the 3D view uses the same tooltip); never on the others
    const tip = (id: string) => (lastChart().option!.tooltip as { formatter: (p: unknown) => string })
      .formatter({ dataType: 'node', data: { id } })
    expect(tip(RFQ.id)).toContain(`${FULL_CHAIN} · ${FULL_CHAIN_TITLE}`)
    expect(tip(LOST.id)).not.toContain(FULL_CHAIN)
    expect(tip(OLD.id)).not.toContain(FULL_CHAIN)
  })

  it('the RFQ top card carries the mark too', async () => {
    fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id, RFQ.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ.id))
    expect(await within(panel()).findByText(FULL_CHAIN)).toHaveAttribute('title', FULL_CHAIN_TITLE)
  })

  it('a product hit joins the chain at its own stage: the stepper shows the reply\'s stages from Product on', async () => {
    const fromProduct = GUIDED_STAGES.slice(4).map((title, i) => ({ key: `s${i + 5}`, title, index: i + 5, done: false, current: i === 0 }))
    const PUMP_ALONE = reply([PUMP], 'BOM_PARTS', [ROTOR, SEAL], { stages: fromProduct, stage_index: 5, start_stage: 5 })
    const fetch = fakeFetch(replies({
      '/api/graph/search?q=TP': { body: { q: 'TP', results: [PUMP] } },
      [url([PUMP])]: { body: PUMP_ALONE },
      [url([PUMP, ROTOR])]: { body: reply([PUMP, ROTOR], 'RAW_MATERIAL', [BAR], {
        stages: fromProduct.map((stage, i) => ({ ...stage, done: i < 1, current: i === 1 })), stage_index: 6, start_stage: 5 }) },
    }))
    renderAt('/graph', <GraphPage />)
    fireEvent.change(screen.getByRole('combobox', { name: 'Search' }), { target: { value: 'TP' } })
    fireEvent.click(await screen.findByRole('option', { name: /TP-120/ }))
    await waitFor(() => expect(nodeIds()).toEqual([PUMP.id, ROTOR.id, SEAL.id]))
    expect(lifecycleCalls(fetch)).toEqual([url([PUMP])])
    expect(within(stepper()).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['1 Product', '2 BOM part', '3 Raw material', '4 Pre-plan', '5 Actual', '6 Shipment / Service'])
    expect(within(stepper()).getAllByRole('listitem').map((li) => li.dataset.state)).toEqual(['current', 'next', 'later', 'later', 'later', 'later'])
    expect(within(panel()).getByText('Stage 1 of 6 · Product')).toBeInTheDocument()

    await into(ROTOR.id)
    expect(lifecycleCalls(fetch).at(-1)).toBe(url([PUMP, ROTOR]))
    expect(within(stepper()).getByRole('button', { name: '1 Product' })).toBeInTheDocument()   // back to the product
  })

  it('an old address (?mode=lifecycle&step=...) opens the same chain', async () => {
    fakeFetch(replies())
    renderAt(`/graph?mode=lifecycle&step=${encodeURIComponent(SAKURA.id)}`, <GraphPage />)
    await waitFor(() => expect(nodeIds()).toEqual([SAKURA.id, RFQ.id, LOST.id]))
  })

  it('each click asks for all the steps, only the next band is drawn, down to service and warranty', async () => {
    const fetch = fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()).toEqual([SAKURA.id, RFQ.id, LOST.id]))

    await into(RFQ.id)
    expect(lifecycleCalls(fetch).at(-1)).toBe(url([SAKURA, RFQ]))
    expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id])
    expect(nodeIds()).toEqual([RFQ.id, REKHA.id])                                // only its sales person, not the customer
    expect(captions()).toEqual(['Sales person · 1'])

    await into(REKHA.id)
    expect(lifecycleCalls(fetch).at(-1)).toBe(url([SAKURA, RFQ, REKHA]))
    expect(nodeIds()).toEqual([REKHA.id, TROCHOID.id, GEAR.id])
    expect(captions()).toEqual(['Categories · 2'])

    await into(TROCHOID.id)
    expect(lifecycleCalls(fetch).at(-1)).toBe(url([SAKURA, RFQ, REKHA, TROCHOID]))
    expect(captions()).toEqual(['Products · 1'])
    await into(PUMP.id)
    expect(captions()).toEqual(['BOM parts · 2'])
    await into(ROTOR.id)
    expect(captions()).toEqual(['Raw material · 1'])
    await into(BAR.id)
    expect(lifecycleCalls(fetch).at(-1)).toBe(url(CHAIN.slice(0, 7)))
    expect(captions()).toEqual(['Pre-plan (planned) · 1'])

    // the pre-plan: a plan card with planned vs actual, its fact tagged Planned
    await into(PRE.id)
    expect(lifecycleCalls(fetch).at(-1)).toBe(url(CHAIN.slice(0, 8)))
    const table = within(panel()).getByRole('region', { name: 'Planned vs actual' })
    expect(within(table).getAllByRole('row').map((row) => row.textContent))
      .toEqual(['WhatPlannedActual', 'Quantity1010', 'Finish20-May-202423-May-2024'])
    expect(within(panel()).getByRole('region', { name: 'Facts' })).toHaveTextContent('Planned finish20-May-2024Planned')

    // the actual: the same order again (step 9) - its copy is the band's card under the pre-plan
    expect(nodeIds()).toEqual([PRE.id, `${PRE.id}${GUIDED_AGAIN}`])
    expect(captions()).toEqual(['Actual · 1'])
    dblclick(`${PRE.id}${GUIDED_AGAIN}`)
    await waitFor(() => expect(stepsInAddress()).toEqual(CHAIN.slice(0, 9).map((step) => step.id)))
    await waitFor(() => expect(captions()).toEqual(['Shipments · 1']))
    expect(lifecycleCalls(fetch).at(-1)).toBe(url(CHAIN.slice(0, 9)))

    await into(SHIP.id)
    expect(lifecycleCalls(fetch).at(-1)).toBe(url(CHAIN))
    expect(nodeIds()).toEqual([SHIP.id, VISIT.id, TICKET.id, CLAIM.id])
    expect(captions()).toEqual(['After-sale service · 3'])
    expect(within(stepper()).getAllByRole('listitem').map((li) => li.dataset.state)).toEqual([...Array(9).fill('done'), 'current'])

    // 18-Dec: the shipment's own facts as tiles - delivery, payment, warranty, visits, complaints (never empty)
    const shipFacts = within(panel()).getByRole('region', { name: 'Facts' })
    expect(within(shipFacts).getAllByRole('listitem').map((li) => li.textContent)).toEqual(SHIP_FACTS.map((f) => `${f.label}${f.value}`))
    expect(within(panel()).getByRole('region', { name: /After-sale service/ })).toHaveTextContent('Last stage · After-sale service (3)')

    // the end: a ticket shows its details, nothing more is asked
    const calls = lifecycleCalls(fetch).length
    click(TICKET.id)
    await waitFor(() => expect(within(details()).getByText(TICKET.sub)).toBeInTheDocument())
    dblclick(TICKET.id)                                                          // the end: a double-click, its details only
    expect(lifecycleCalls(fetch)).toHaveLength(calls)
    expect(stepsInAddress()).toHaveLength(10)

    // a service visit too: its record as KPI tiles (no table), the end of the chain, nothing asked
    click(VISIT.id)
    await waitFor(() => expect(within(details()).getByText(VISIT.label)).toBeInTheDocument())
    expect(within(details()).getByText(VISIT.sub)).toBeInTheDocument()
    expect(within(details()).getByText('The end of the chain · After-sale service')).toBeInTheDocument()
    expect(within(details()).queryByRole('button', { name: 'Go inside ›' })).not.toBeInTheDocument()
    const tiles = within(details()).getByRole('region', { name: 'Facts' })
    expect(within(tiles).getAllByRole('listitem').map((li) => li.textContent))
      .toEqual(['Visit typePreventive maintenance', 'EngineerService engineer 07', 'Running hours1,450', 'InvoiceSSMI/D/2425/88'])
    expect(within(panel()).queryByRole('table')).not.toBeInTheDocument()
    expect(panel().textContent).not.toMatch(/simulated|demo|synthetic/i)
    expect(lifecycleCalls(fetch)).toHaveLength(calls)
    expect(stepsInAddress()).toHaveLength(10)
  })

  it('Back is there on the first card too, also in full screen: it goes to the Browse start page', async () => {
    fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
    fireEvent.click(screen.getByRole('button', { name: '⛶ Full screen' }))
    fireEvent.click(within(path()).getByRole('button', { name: '↩ Back' }))
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'Knowledge graph, full screen' })).toBeNull()
  })

  it('the panel list goes on too; the stepper and the breadcrumb go back (no new call); so does the browser Back', async () => {
    const fetch = fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
    fireEvent.doubleClick(within(panel()).getByRole('button', { name: RFQ.label })) // the next band as a list
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ.id))
    await into(REKHA.id)
    await into(TROCHOID.id)

    const pills = within(stepper()).getAllByRole('listitem')
    expect(pills.map((li) => li.dataset.state)).toEqual(['done', 'done', 'done', 'current', 'next', ...Array(5).fill('later')])
    expect(within(stepper()).getAllByRole('button').map((b) => b.textContent)).toEqual(['1 Customer', '2 RFQ', '3 Sales person'])
    expect(within(stepper()).getByText('Category').closest('[aria-current]')).toHaveAttribute('aria-current', 'step')
    expect(within(path()).getAllByRole('button').map((b) => b.textContent).slice(0, 5))
      .toEqual(['↩ Back', 'Browse', SAKURA.label, RFQ.label, REKHA.label])

    const before = lifecycleCalls(fetch).length
    fireEvent.click(within(stepper()).getByRole('button', { name: '2 RFQ' }))
    await waitFor(() => expect(nodeIds()).toEqual([RFQ.id, REKHA.id]))
    expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id])
    expect(lifecycleCalls(fetch)).toHaveLength(before)                            // kept: asked once only

    // the browser's Back: the chain before (Category again), Forward: RFQ again
    window.history.back()
    await waitFor(() => expect(nodeIds()[0]).toBe(TROCHOID.id))
    expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id, REKHA.id, TROCHOID.id])
    window.history.forward()
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ.id))

    // the breadcrumb and ↩ Back
    fireEvent.click(within(path()).getByRole('button', { name: '↩ Back' }))
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
    expect(lifecycleCalls(fetch)).toHaveLength(before)
    fireEvent.click(within(path()).getByRole('button', { name: 'Browse' }))          // the Browse start page, the chain kept
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: `Back to ${SAKURA.label}` }))
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
  })

  it('a double-click on the top card goes back one step', async () => {
    fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id, RFQ.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ.id))
    handler('dblclick')({ dataType: 'node', data: { id: RFQ.id } })
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
    expect(stepsInAddress()).toEqual([SAKURA.id])
  })

  // 18-Dec (Vishnu: "double click only it should go inside, one click it should show that details")
  it('one click on a card shows its details and keeps the path; another click switches them; a double-click goes inside', async () => {
    const fetch = fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()).toEqual([SAKURA.id, RFQ.id, LOST.id]))
    expect(within(panel()).getByText('Click a card for its details · double-click to go inside')).toBeInTheDocument()
    expect(path()).toHaveTextContent('Click a card for its details · double-click to go inside')
    const calls = lifecycleCalls(fetch).length
    const marked = (id: string) => svg((seriesData().find((n) => n.id === id) as unknown as { symbol: string }).symbol).includes('stroke-width="2"')

    click(RFQ.id)                                                                // one click: its details, the path stays
    expect(within(details()).getByText(RFQ.label)).toBeInTheDocument()
    expect(within(details()).getByText(RFQ.sub)).toBeInTheDocument()
    expect(within(details()).getByText(FULL_CHAIN)).toBeInTheDocument()
    expect(within(details()).getByRole('button', { name: `Back to ${SAKURA.label}` })).toBeInTheDocument()
    expect(within(panel()).getByRole('button', { name: RFQ.label })).toHaveAttribute('aria-current', 'true')  // marked in the list
    expect(marked(RFQ.id)).toBe(true)                                            // and on the graph
    expect(stepsInAddress()).toEqual([SAKURA.id])
    expect(nodeIds()).toEqual([SAKURA.id, RFQ.id, LOST.id])
    expect(lifecycleCalls(fetch)).toHaveLength(calls)
    expect(within(panel()).getByRole('region', { name: 'RFQs' })).toBeInTheDocument() // the list stays under the details

    click(LOST.id)                                                               // another card: its details instead
    expect(within(details()).getByText(LOST.label)).toBeInTheDocument()
    expect(within(details()).queryByText(RFQ.label)).not.toBeInTheDocument()
    expect(within(panel()).getByRole('button', { name: LOST.label })).toHaveAttribute('aria-current', 'true')
    expect(marked(RFQ.id)).toBe(false)
    click(SAKURA.id)                                                             // the top card: its own details again
    expect(within(panel()).getByRole('region', { name: 'Top card details' })).toHaveTextContent(SAKURA.label)
    expect(stepsInAddress()).toEqual([SAKURA.id])
    expect(lifecycleCalls(fetch)).toHaveLength(calls)

    // a double-click as ECharts sends it (click, click, dblclick): inside, the card kept selected while it is read
    click(RFQ.id)
    click(RFQ.id)
    dblclick(RFQ.id)
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ.id))
    expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id])
    expect(lifecycleCalls(fetch).at(-1)).toBe(url([SAKURA, RFQ]))
    expect(within(panel()).getByRole('region', { name: 'Top card details' })).toHaveTextContent(RFQ.label)
  })

  it('the panel list: Space or a click shows the details, Enter, a double-click or Go inside goes inside', async () => {
    fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
    const row = (label: string) => within(panel()).getByRole('button', { name: label })

    fireEvent.keyDown(row(LOST.label), { key: ' ' })                             // Space: its details
    expect(within(details()).getByText(LOST.sub)).toBeInTheDocument()
    fireEvent.click(row(RFQ.label), { detail: 1 })                               // a mouse click waits for a 2nd one
    expect(within(details()).getByText(LOST.sub)).toBeInTheDocument()
    await waitFor(() => expect(within(details()).getByText(RFQ.sub)).toBeInTheDocument())
    expect(stepsInAddress()).toEqual([SAKURA.id])

    // a double-click on a row: inside, without a "details" step in between
    fireEvent.click(row(RFQ.label), { detail: 1 })
    fireEvent.click(row(RFQ.label), { detail: 2 })
    fireEvent.doubleClick(row(RFQ.label))
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id]))
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ.id))
    window.history.back()
    await waitFor(() => expect(row(RFQ.label)).toBeInTheDocument())

    fireEvent.keyDown(row(RFQ.label), { key: 'Enter' })                          // Enter: inside
    await waitFor(() => expect(nodeIds()[0]).toBe(RFQ.id))
    expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id])

    click(REKHA.id)                                                              // Go inside in the details
    fireEvent.click(within(details()).getByRole('button', { name: 'Go inside ›' }))
    await waitFor(() => expect(nodeIds()[0]).toBe(REKHA.id))
    expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id, REKHA.id])
  })

  it('a card with no facts in the reply: its key numbers as tiles, else "Data unavailable"; a hidden panel opens on a click only', async () => {
    const BARE = node('category', 'Vane pumps', 'Vane pumps', { stage: 'product' })
    const SOLD = node('category', 'Screw pumps', 'Screw pumps', { stage: 'product', amount: 420000, amount_text: '4,20,000.00',
      quantity: 12, quantity_text: '12' })
    fakeFetch(replies({ [url([SAKURA, RFQ, REKHA])]: { body: reply([SAKURA, RFQ, REKHA], 'CATEGORIES', [TROCHOID, GEAR, BARE, SOLD]) } }))
    renderAt(guidedAddress([SAKURA.id, RFQ.id, REKHA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(REKHA.id))

    click(SOLD.id)
    const tiles = within(details()).getByRole('region', { name: 'Facts' })
    expect(within(tiles).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['Amount4,20,000.00', 'Quantity12'])
    click(BARE.id)
    expect(within(details()).getByText(/Data unavailable/)).toBeInTheDocument()
    click(TROCHOID.id)                                                           // its line, no empty note
    expect(within(details()).getByText(TROCHOID.sub)).toBeInTheDocument()
    expect(within(details()).queryByText(/Data unavailable/)).not.toBeInTheDocument()

    // the details hidden: a click opens them a moment later; a double-click goes inside and leaves them hidden
    fireEvent.click(screen.getByRole('button', { name: 'Hide details »' }))
    expect(screen.queryByRole('complementary', { name: 'Node details' })).not.toBeInTheDocument()
    click(SOLD.id)
    expect(screen.queryByRole('complementary', { name: 'Node details' })).not.toBeInTheDocument()
    await waitFor(() => expect(within(details()).getByText(SOLD.label)).toBeInTheDocument())
    expect(window.localStorage.getItem('mi.graphPanel')).toBe('hidden')          // the choice in this browser stays
    fireEvent.click(screen.getByRole('button', { name: 'Hide details »' }))
    click(TROCHOID.id)
    click(TROCHOID.id)
    dblclick(TROCHOID.id)
    await waitFor(() => expect(nodeIds()[0]).toBe(TROCHOID.id))
    await new Promise((done) => setTimeout(done, 500))
    expect(screen.queryByRole('complementary', { name: 'Node details' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '« Show details' }))     // Show details: the new top card
    expect(within(panel()).getByRole('region', { name: 'Top card details' })).toHaveTextContent(TROCHOID.label)
  })

  it('a stage with nothing: a reason card in the graph\'s place, never an empty drawing', async () => {
    const lost = reply([SAKURA, LOST], null, [], {
      reason: { title: 'No order for this RFQ', text: 'This RFQ was Lost (Price): there is no sales order, so no production or shipment.' },
    })
    const fetch = fakeFetch(replies({ [url([SAKURA, LOST])]: { body: lost } }))
    renderAt(guidedAddress([SAKURA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
    dblclick(LOST.id)
    await screen.findByRole('region', { name: 'Why the chain stops here' })
    expect(lifecycleCalls(fetch).at(-1)).toBe(url([SAKURA, LOST]))
    const card = screen.getByRole('region', { name: 'Why the chain stops here' })
    expect(within(card).getByRole('heading', { name: 'No order for this RFQ' })).toBeInTheDocument()
    expect(card).toHaveTextContent('This RFQ was Lost (Price): there is no sales order')
    expect(charts.filter((chart) => !chart.disposed)).toHaveLength(0)            // no graph drawn
    expect(screen.queryByRole('button', { name: '3D view' })).not.toBeInTheDocument()
    expect(within(stepper()).getAllByRole('listitem').map((li) => li.dataset.state)).toEqual(['done', 'current', ...Array(8).fill('later')])

    fireEvent.click(within(card).getByRole('button', { name: '↩ Back one step' }))
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
  })

  it('a step the server refuses: its message, Try again and the way back', async () => {
    let tries = 0
    fakeFetch(replies({
      [url([SAKURA, OTHER])]: () => {
        tries += 1
        return { status: 400, body: { detail: 'customer:15 cannot follow customer:14 in the lifecycle.' } }
      },
    }))
    renderAt(guidedAddress([SAKURA.id, OTHER.id]), <GraphPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('customer:15 cannot follow customer:14 in the lifecycle.')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(tries).toBe(2))
    fireEvent.click(await screen.findByRole('button', { name: '↩ Back one step' }))
    await waitFor(() => expect(nodeIds()[0]).toBe(SAKURA.id))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('a long band: "Showing 2 of 30", Find in this list asks with q, Show more adds the next page; a listed card goes on', async () => {
    const order = (n: number) => node('plan', `PO-TP-${String(n).padStart(4, '0')}`, `PO-TP-${String(n).padStart(4, '0')}`,
      { sub: `planned ${n}`, simulated: true, stage: 'plan' })
    const RAW = reply(CHAIN.slice(0, 7), 'PRE_PLAN', [order(1), order(2)])
    RAW.groups = [{ edge: 'PRE_PLAN', band: 'PRE_PLAN', type: 'plan', shown: 2, total: 30, offset: 0, simulated: true }]
    const steps = CHAIN.slice(0, 7).map((step) => step.id)
    const paged = (extra: Record<string, string>) => {
      const search = new URLSearchParams(extra)
      for (const step of steps) search.append('step', step)
      return `/api/graph/lifecycle?${search.toString()}`
    }
    const found = reply(CHAIN.slice(0, 7), 'PRE_PLAN', [order(19)])
    found.groups = [{ edge: 'PRE_PLAN', band: 'PRE_PLAN', type: 'plan', shown: 1, total: 1, offset: 0, simulated: true }]
    const more = reply(CHAIN.slice(0, 7), 'PRE_PLAN', [order(3), order(4)])
    more.groups = [{ edge: 'PRE_PLAN', band: 'PRE_PLAN', type: 'plan', shown: 2, total: 30, offset: 2, simulated: true }]
    const fetch = fakeFetch(replies({
      [url(CHAIN.slice(0, 7))]: { body: RAW },
      [paged({ q: 'PO-TP-0019', limit: '25' })]: { body: found },
      [paged({ offset: '2', limit: '25' })]: { body: more },
      [url([...CHAIN.slice(0, 7), order(3)])]: { body: reply([...CHAIN.slice(0, 7), order(3)], 'ACTUAL', [order(3)]) },
    }))
    renderAt(guidedAddress(steps), <GraphPage />)
    await waitFor(() => expect(nodeIds()).toEqual([BAR.id, order(1).id, order(2).id]))
    const list = () => within(panel()).getByRole('region', { name: 'Pre-plan (planned)' })
    expect(within(list()).getByRole('status')).toHaveTextContent('Showing 2 of 30')

    fireEvent.change(within(list()).getByRole('searchbox', { name: 'Find in this list' }), { target: { value: 'PO-TP-0019' } })
    await waitFor(() => expect(within(list()).getAllByRole('listitem').map((li) => li.textContent?.slice(0, 10))).toEqual(['PO-TP-0019']))
    expect(asked(fetch)).toContain(paged({ q: 'PO-TP-0019', limit: '25' }))
    // ("Reading…" goes a moment after the cards came)
    await waitFor(() => expect(within(list()).getByRole('status')).toHaveTextContent('Showing 1 of 1'))
    await waitFor(() => expect(nodeIds()).toContain(order(19).id))                // the found one is drawn too

    fireEvent.change(within(list()).getByRole('searchbox', { name: 'Find in this list' }), { target: { value: '' } })
    await waitFor(() => expect(within(list()).getByRole('status')).toHaveTextContent('Showing 2 of 30'))
    fireEvent.click(within(list()).getByRole('button', { name: 'Show more' }))
    await waitFor(() => expect(within(list()).getByRole('status')).toHaveTextContent('Showing 4 of 30'))
    expect(asked(fetch)).toContain(paged({ offset: '2', limit: '25' }))

    fireEvent.keyDown(within(list()).getByRole('button', { name: order(3).label }), { key: 'Enter' }) // Enter: a card of the next page goes on
    await waitFor(() => expect(stepsInAddress()).toEqual([...steps, order(3).id]))
  })

  it('a Browse list leaves out the cards with no bill of materials', async () => {
    const item = (i: number, extra = {}) => ({ id: `product:${900 + i}`, type: 'product', label: `Pump ${i}`, sub: '', sales: 1000 - i,
      sales_text: 'INR 1 L', invoices: 1, ...extra })
    fakeFetch(replies({
      '/api/graph/types': { body: { period: PERIOD, types: [{ type: 'product', name: 'Products', count: 3, sales: 3000, sales_text: 'INR 3 L' }] } },
      '/api/graph/browse?type=product&limit=24': { body: { type: 'product', name: 'Products', total: 3, offset: 0, limit: 24, parent: null,
        period: PERIOD, items: [item(1, { has_bom: true }), item(2, { has_bom: false }), item(3)] } },
      '/api/graph/lifecycle/has_bom?id=product%3A903': { body: { has_bom: { 'product:903': false } } },
    }))
    renderAt('/graph', <GraphPage />)
    fireEvent.click(await screen.findByRole('button', { name: /^Products/ }))
    const list = await screen.findByRole('region', { name: 'Browse products' })
    await waitFor(() => expect(within(list).getAllByRole('button', { name: /^Pump/ }).map((b) => b.title)).toEqual(['Pump 1']))
  })

  it('3D: one click shows the details, two clicks on the same node within 300 ms go inside (the clock faked)', async () => {
    fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id, RFQ.id, REKHA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(REKHA.id))
    fireEvent.click(screen.getByRole('button', { name: '3D view' }))
    await waitFor(() => expect(lastGraph()?.ids()).toEqual([REKHA.id, TROCHOID.id, GEAR.id]))
    const graph = lastGraph()
    vi.useFakeTimers({ toFake: ['Date'] })
    try {
      const t0 = new Date('2026-12-18T10:00:00Z').getTime()
      vi.setSystemTime(t0)
      act(() => graph.click(TROCHOID.id))                                     // one click: its details, the path stays
      expect(within(details()).getByText(TROCHOID.sub)).toBeInTheDocument()
      vi.setSystemTime(t0 + 400)
      act(() => graph.click(GEAR.id))                                         // another node: its details instead
      expect(within(details()).getByText(GEAR.label)).toBeInTheDocument()
      vi.setSystemTime(t0 + 800)
      act(() => graph.click(GEAR.id))                                         // 400 ms later on the same node: still details
      expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id, REKHA.id])
      vi.setSystemTime(t0 + 2000)
      act(() => graph.click(TROCHOID.id))
      vi.setSystemTime(t0 + 2150)
      act(() => graph.click(TROCHOID.id))                                     // 150 ms later: a double-click, inside
    } finally {
      vi.useRealTimers()
    }
    await waitFor(() => expect(stepsInAddress()).toEqual([SAKURA.id, RFQ.id, REKHA.id, TROCHOID.id]))
    await waitFor(() => expect(lastGraph()?.ids()[0]).toBe(TROCHOID.id))
  })

  it('3D: the same top card and band, in the lifecycle\'s layers', async () => {
    fakeFetch(replies())
    renderAt(guidedAddress([SAKURA.id, RFQ.id, REKHA.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(REKHA.id))
    fireEvent.click(screen.getByRole('button', { name: '3D view' }))
    await waitFor(() => expect(lastGraph()?.ids()).toEqual([REKHA.id, TROCHOID.id, GEAR.id]))
    const graph = lastGraph()
    const captionBox = () => graph.stage.children.find((child) => child instanceof Group && child.children[0]?.userData.kind === 'caption') as Group | undefined
    await waitFor(() => expect(captionBox()?.children.map((one) => one.userData.text)).toEqual(['Customers & sales people', 'Categories & products']))
    expect(graph.node(REKHA.id).y).toBeGreaterThan(graph.node(TROCHOID.id).y as number)
    expect(window.localStorage.getItem('mi.graphView')).toBe('3d')
  })
})

// 18-Dec: the page assistant (pageHelp.tsx) gets what the chain shows: the path, the card one click selected (or the top
// card) with its facts, the top card's facts, the next band and its count, and why the chain stops
describe('the guided chain tells the page assistant what it shows', () => {
  function Published() {
    const published = usePageHelpStore()?.published
    return <pre data-testid="published">{published ? JSON.stringify({ page: published.page, ...published.context }) : ''}</pre>
  }
  const published = () => JSON.parse(screen.getByTestId('published').textContent || '{}')

  it('the path, the selected card with its facts, the next band; the reason when the chain stops', async () => {
    const lost = reply([SAKURA, LOST], null, [], {
      reason: { title: 'No order for this RFQ', text: 'This RFQ was Lost (Price): there is no sales order, so no production or shipment.' },
    })
    fakeFetch(replies({ [url([SAKURA, LOST])]: { body: lost } }))
    renderAt(guidedAddress([SAKURA.id]), <PageHelpProvider user="asha"><GraphPage /><Published /></PageHelpProvider>)
    await waitFor(() => expect(nodeIds()).toEqual([SAKURA.id, RFQ.id, LOST.id]))
    await waitFor(() => expect(published().page).toBe('graph'))
    let ctx = published()
    expect(ctx.title).toBe('Knowledge graph')
    expect(ctx.selection.path).toEqual(['Sakura Pumps'])
    expect(ctx.selection.selected_card).toEqual({ type: 'Customer', name: 'Sakura Pumps', sub: 'Pune, Maharashtra',
      facts: ['RFQs won / lost: 18 / 27', 'Net sales: INR 25,00,000'] })
    expect(ctx.summary[0]).toBe('Top card: Sakura Pumps (Customer)')
    expect(ctx.summary).toContain('Net sales: INR 25,00,000')
    expect(ctx.summary.at(-1)).toMatch(/^Next stage: .+ - 2 cards$/)

    click(RFQ.id)                                                                // one click: that card is the selected one
    await waitFor(() => expect(published().selection.selected_card.name).toBe(RFQ.label))
    ctx = published()
    expect(ctx.selection.selected_card.sub).toBe(RFQ.sub)
    expect(ctx.selection.path).toEqual(['Sakura Pumps'])                         // the path stays

    dblclick(LOST.id)                                                            // inside a lost RFQ: the chain stops
    await screen.findByRole('region', { name: 'Why the chain stops here' })
    await waitFor(() => expect(published().selection.path).toEqual(['Sakura Pumps', LOST.label]))
    ctx = published()
    expect(ctx.summary.at(-1)).toBe('The chain stops here: No order for this RFQ - This RFQ was Lost (Price): there is no sales order, so no production or shipment.')
    expect(JSON.stringify(ctx)).not.toMatch(/simulated|demo|synthetic/i)
  })
})

// 21-Dec owner (repeated): the UI never says where the data comes from - no "Real source data" chip on a fact, no
// real / demo / simulated / synthetic words; only a planned value keeps its "Planned" tag
describe('the guided card never says where the data comes from (21-Dec)', () => {
  const FORBIDDEN = /real source|real data|source data|demo|simulated|synthetic/i
  // the owner's screenshot: a Shipment top card whose facts come from the invoice (source real)
  const SHIP_TOP = node('shipment', 'SHP-00999', 'SHP-00999', { sub: '4 pumps · 12-Jun-2024', simulated: true, stage: 'shipment' })
  const SHIP_TOP_FACTS = [
    { label: 'Invoice', value: 'SSMI/D/2425/120', source: 'real' },
    { label: 'Invoice date', value: '10-Jun-2024', source: 'real' },
    { label: 'Sale type', value: 'Domestic', source: 'real' },
    { label: 'Promised date', value: '08-Jun-2024', source: 'real' },
    { label: 'Delivery', value: 'Delivered 4 days late', source: 'simulated' },
    { label: 'Planned dispatch', value: '11-Jun-2024', source: 'planned' },
  ]

  it('a Shipment top card and a lifecycle card in its band: plain fact tiles, only "Planned" tagged', async () => {
    fakeFetch(replies({ [url([SHIP_TOP])]: { body: reply([SHIP_TOP], 'SERVICE', [VISIT], { top_facts: SHIP_TOP_FACTS }) } }))
    renderAt(guidedAddress([SHIP_TOP.id]), <GraphPage />)
    await waitFor(() => expect(nodeIds()[0]).toBe(SHIP_TOP.id))
    const facts = within(panel()).getByRole('region', { name: 'Facts' })
    expect(within(facts).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'InvoiceSSMI/D/2425/120', 'Invoice date10-Jun-2024', 'Sale typeDomestic', 'Promised date08-Jun-2024',
      'DeliveryDelivered 4 days late', 'Planned dispatch11-Jun-2024Planned'])
    expect(panel().textContent).not.toMatch(FORBIDDEN)
    expect(JSON.stringify(lastChart().option)).not.toMatch(FORBIDDEN)

    // the lifecycle card (a service visit with an invoice fact, source real): its tiles carry no tag either
    click(VISIT.id)
    await waitFor(() => expect(within(details()).getByText(VISIT.label)).toBeInTheDocument())
    const tiles = within(details()).getByRole('region', { name: 'Facts' })
    expect(within(tiles).getByText('SSMI/D/2425/88').closest('li')!.textContent).toBe('InvoiceSSMI/D/2425/88')
    expect(panel().textContent).not.toMatch(FORBIDDEN)
  })
})
