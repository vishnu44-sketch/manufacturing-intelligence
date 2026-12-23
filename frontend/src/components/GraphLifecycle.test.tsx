// Knowledge graph, 17-Dec (Vishnu: "customer, then RFQ, then sales person, product category and names, BOM, raw,
// pre-plan, actual plan, shipment, warranty and service - the same for all"): the customer lifecycle in the same
// path. A customer's tree adds its RFQs; a product's its Planned builds / Shipped / Service tickets / Warranty claims;
// a lifecycle card extends the path down the chain shipment -> serial -> ticket -> claim -> the suspected BOM item;
// lifecycle bands are keyed by group.band, never carry a "simulated" badge (18-Dec) and never "See all"; a top card shows
// its Lifecycle facts (21-Dec: no source tag); a planned build shows planned vs actual. ECharts is a fake (jsdom has no
// canvas): the tests read the option it gets.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { bandsOf, buildGraphOption, nodeTip, planLine, topLines } from '../charts/graphOption'
import { LINK_WORDS, TYPE_ICONS, linkPill } from '../charts/graphLook'
import { readColours } from '../charts/chartOption'
import { charts } from '../test/fakeEcharts'
import type { GraphEdge, GraphGroup, GraphNode } from '../types'
import { bandTotals } from './GraphPage'
import {
  BAND_ORDER, LIFECYCLE_BANDS, LIFECYCLE_TYPES, TYPE_COLOURS, TYPE_NAMES, TYPE_ORDER, TYPE_PLURALS, bandName,
  canExtendPath, groupTitle, isLifecycleBand, planVsActual, salesRun,
} from './graphData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))

afterEach(() => { charts.length = 0 })

function node(type: GraphNode['type'], key: string, label: string, amount: number | null, extra: Partial<GraphNode> = {}): GraphNode {
  return { id: `${type}:${key}`, type, type_name: TYPE_NAMES[type], key, label, sub: '', amount,
    amount_text: amount === null ? '' : amount.toLocaleString('en-IN', { minimumFractionDigits: 2 }), ...extra }
}

function edge(source: string, target: string, type: string, extra: Partial<GraphEdge> = {}): GraphEdge {
  return { id: `${source}|${type}|${target}`, source, target, type, ...extra }
}

const sim = (source: string, target: string, type: string, extra: Partial<GraphEdge> = {}) =>
  edge(source, target, type, { simulated: true, ...extra })

const group = (band: string, type: GraphNode['type'], total: number, shown = total): GraphGroup =>
  ({ edge: band, band, type, shown, total, simulated: true })


// the chain: Aurora -> its RFQs; Aurora -> TP-120 -> shipped SHP-001 -> serial SN-1001 -> ticket TKT-01 -> claim
// WC-01 -> the suspected item (the shaft seal) -> its supplier
const AURORA = node('customer', '16', 'Aurora Hydraulics', 2500000, { sub: 'Pune, Maharashtra', stage: 'customer' })
const PRIYA = node('sales_person', '4', 'Priya Nair', 2500000, { stage: 'sales' })
const PUMP = node('product', '849', 'TP-120 trochoid pump', 2500000, { sub: 'FG00849 · Trochoid pumps', stage: 'product' })
const RFQ1 = node('rfq', 'RFQ-2026-0012', 'RFQ-2026-0012', null, { sub: 'Won · 3 lines · INR 4,20,000', simulated: true, stage: 'rfq' })
const PLAN = node('plan', 'PO-7001', 'PO-7001', null, { simulated: true, stage: 'plan',
  sub: 'planned 120 · made 118 · planned finish 10-Nov-2026 · actual finish 12-Nov-2026' })
const SHIP = node('shipment', 'SHP-001', 'SHP-001', null, { sub: 'Delivered 14-Nov-2026 · on time', simulated: true, stage: 'shipment' })
const SERIAL = node('serial', 'SN-1001', 'SN-1001', null, { sub: 'Built 12-Nov-2026', simulated: true, stage: 'serial' })
const TICKET = node('ticket', 'TKT-01', 'TKT-01', null, { sub: 'Leak · High · in warranty', simulated: true, stage: 'service' })
const CLAIM = node('claim', 'WC-01', 'WC-01', null, { sub: 'Accepted · Replace part · INR 3,400', simulated: true, stage: 'warranty' })
const SEAL = node('item', 'PP-SEAL-22', 'PP-SEAL-22', null, { sub: 'Shaft seal 22 mm', simulated: true, stage: 'bom',
  item_type: 'Purchased part' })








// 17-Dec: the page itself is now the guided chain (GraphGuided.test.tsx): the old all-bands drill of the page is
// gone, so its page tests were taken out; the rules and the drawing of these bands are still tested below.
describe('the lifecycle rules on the page (pure)', () => {
  it('the six types: a name, a plural, a colour of their own (no two the same) and an icon; the bands\' captions', () => {
    expect(LIFECYCLE_TYPES).toEqual(['rfq', 'plan', 'shipment', 'serial', 'ticket', 'claim', 'visit'])   // 18-Dec: + visit
    expect(TYPE_ORDER).toEqual(expect.arrayContaining(LIFECYCLE_TYPES))
    expect(new Set(TYPE_ORDER.map((type) => TYPE_COLOURS[type].toLowerCase())).size).toBe(TYPE_ORDER.length)
    expect(LIFECYCLE_TYPES.map((type) => TYPE_NAMES[type]))
      .toEqual(['RFQ', 'Planned build', 'Shipment', 'Serial', 'Service ticket', 'Warranty claim', 'Service visit'])
    expect(LIFECYCLE_TYPES.map((type) => bandName(type)))
      .toEqual(['RFQs', 'Planned builds', 'Shipments', 'Serials', 'Service tickets', 'Warranty claims', 'Service visits'])
    expect(LIFECYCLE_TYPES.every((type) => TYPE_PLURALS[type] && TYPE_ICONS[type])).toBe(true)
    expect(['RFQS', 'PLANNED_BUILDS', 'SHIPPED', 'SERVICE', 'WARRANTY', 'BUILT', 'CARRIED', 'BUILT_BY', 'SHIPPED_IN'].map(bandName))
      .toEqual(['RFQs', 'Planned builds', 'Shipments', 'Service tickets', 'Warranty claims', 'Serials built', 'Serials shipped', 'Build order', 'Shipment'])
    expect(LIFECYCLE_BANDS.every((band) => isLifecycleBand(band) && LINK_WORDS[band])).toBe(true)
    expect(isLifecycleBand('MADE_OF')).toBe(false)
    expect(groupTitle('SERVICE', 'ticket', 2, 5, 'SERVICE')).toBe('Service tickets (top 2 of 5)')
    expect(bandTotals([group('RFQS', 'rfq', 40), { edge: 'BOUGHT', type: 'product', shown: 1, total: 7 }]))
      .toEqual({ RFQS: 40, product: 7 })
    // the lifecycle bands after the sales and BOM bands, in the lifecycle's order
    expect(BAND_ORDER.customer.indexOf('RFQS')).toBeGreaterThan(BAND_ORDER.customer.indexOf('product'))
    const product = BAND_ORDER.product
    expect(product.indexOf('MADE_OF')).toBeLessThan(product.indexOf('PLANNED_BUILDS'))
    expect(['PLANNED_BUILDS', 'SHIPPED', 'SERVICE', 'WARRANTY'].map((band) => product.indexOf(band)))
      .toEqual([...['PLANNED_BUILDS', 'SHIPPED', 'SERVICE', 'WARRANTY'].map((band) => product.indexOf(band))].sort((a, b) => a - b))
    expect(linkPill(sim(SERIAL.id, PLAN.id, 'BUILT_BY'))).toBe('Built by')
  })

  it('canExtendPath: a lifecycle band, a lifecycle card and any card under a lifecycle top card go on', () => {
    expect(canExtendPath([AURORA], RFQ1, 'open', 'RFQS')).toBe(true)
    expect(canExtendPath([AURORA, PUMP], SHIP, 'open', 'SHIPPED')).toBe(true)
    expect(canExtendPath([AURORA, PUMP], SHIP, 'open', '')).toBe(true)                // a lifecycle card
    expect(canExtendPath([AURORA, RFQ1], PRIYA, 'open', 'HANDLED_BY')).toBe(true)      // under an RFQ
    expect(canExtendPath([AURORA, PUMP, SHIP, SERIAL, TICKET, CLAIM], SEAL, 'open', 'SUSPECTED')).toBe(true)
    expect(canExtendPath([AURORA, PUMP, SHIP], SERIAL, 'end', 'CARRIED')).toBe(false)  // the path ended
    // the sales rules skip the lifecycle steps: Aurora -> RFQ -> pump still knows the customer
    expect(salesRun(['customer', 'rfq', 'product'])).toEqual(['customer', 'product'])
    expect(salesRun(['customer', 'rfq'])).toBeNull()
    expect(canExtendPath([AURORA, RFQ1, PUMP], PRIYA, 'open', 'HANDLED_BY')).toBe(true)
    expect(canExtendPath([AURORA, RFQ1, PUMP], node('customer', '17', 'Other', 1), 'open', 'BOUGHT')).toBe(false)
  })

  it('planVsActual: the reply\'s plan_facts, else read from the second line', () => {
    expect(planVsActual(PLAN)).toEqual([{ label: 'Quantity', planned: '120', actual: '118' },
      { label: 'Finish', planned: '10-Nov-2026', actual: '12-Nov-2026' }])
    expect(planVsActual({ ...PLAN, sub: 'planned 40 · planned start 01-Dec-2026 · planned finish 05-Dec-2026' })).toEqual([
      { label: 'Quantity', planned: '40', actual: '-' }, { label: 'Start', planned: '01-Dec-2026', actual: '-' },
      { label: 'Finish', planned: '05-Dec-2026', actual: '-' }])
    const given = [{ label: 'Quantity', planned: '50', actual: '50' }]
    expect(planVsActual({ ...PLAN, plan_facts: given })).toBe(given)
    expect(planVsActual({ ...PLAN, sub: 'Released' })).toEqual([])
    expect(planLine(PLAN)).toBe('Planned 120 · made 118 · finish 10-Nov-2026 / 12-Nov-2026')
    expect(topLines({ ...PLAN, path_state: 'open' })).toEqual(['Planned build', 'Planned 120 · made 118 · finish 10-Nov-2026 / 12-Nov-2026'])
  })

  it('a band of lifecycle cards is keyed by its link, has no simulated / demo words, and its lines are solid', () => {
    const data = { nodes: [SERIAL, PLAN, SHIP, TICKET], edges: [sim(SERIAL.id, PLAN.id, 'BUILT_BY'),
      sim(SERIAL.id, SHIP.id, 'SHIPPED_IN'), sim(SERIAL.id, TICKET.id, 'SERVICE')] }
    const bands = bandsOf(data, SERIAL)
    expect(bands.map((band) => [band.key, band.nodes.map((n) => n.id)]))
      .toEqual([['BUILT_BY', [PLAN.id]], ['SHIPPED_IN', [SHIP.id]], ['SERVICE', [TICKET.id]]])
    const option = buildGraphOption(data, readColours(), { center: SERIAL.id }) as { series: { links: { edgeId?: string; lineStyle: { type?: string } }[] }[] }
    // 18-Dec owner: no "Demo data" / simulated / synthetic words anywhere (pictures, captions, tooltips)
    expect(JSON.stringify(option)).not.toMatch(/simulated|demo|synthetic/i)
    expect(data.nodes.map(nodeTip).join('')).not.toMatch(/simulated|demo|synthetic/i)
    expect(option.series[0].links.filter((l) => l.edgeId).every((l) => l.lineStyle.type !== 'dashed')).toBe(true)
  })

  it('21-Dec owner: a lifecycle card with facts from the invoice never says where its data comes from', () => {
    const facts = [{ label: 'Invoice', value: 'SSMI/D/2627/14', source: 'real' }, { label: 'Invoice date', value: '13-Nov-2026', source: 'real' },
      { label: 'Delivery', value: 'On time', source: 'simulated' }]
    const top = { ...SHIP, lifecycle_facts: facts, facts }
    const data = { nodes: [top, SERIAL], edges: [sim(SHIP.id, SERIAL.id, 'CARRIED')] }
    const forbidden = /real source|real data|source data|demo|simulated|synthetic/i
    expect(JSON.stringify(buildGraphOption(data, readColours(), { center: SHIP.id }))).not.toMatch(forbidden)
    expect([nodeTip(top), ...topLines({ ...top, path_state: 'open' })].join(' ')).not.toMatch(forbidden)
  })
})
