// Knowledge graph, 17-Dec (Vishnu: "if I click a product it shows nothing ... bring raw materials, drill down, drill
// up, drill across - only what is related to what I select"): the simulated BOM in the same path. A product's tree
// adds the BOM bands (Made of / Supplied by / Shares parts with), a card of a BOM band extends the path
// (?step=item:CODE), an item's top card has no sales numbers but its BOM facts (18-Dec: no "simulated" badge on the
// BOM any more), '2 per' is on a card and its line's tooltip, a 400 from the server is shown as its own words, and a raw
// material goes up to a finished product whose sales drill goes on. ECharts is a fake (jsdom has no canvas): the
// tests read the option it gets.
import { afterEach, describe, expect, it, vi } from 'vitest'
import { bandsOf, buildGraphOption } from '../charts/graphOption'
import { linkFact } from '../charts/graphLook'
import { readColours } from '../charts/chartOption'
import { charts } from '../test/fakeEcharts'
import type { GraphEdge, GraphGroup, GraphNode } from '../types'
import { bandTotals } from './GraphPage'
import {
  BAND_ORDER, BOM_BANDS, TYPE_COLOURS, TYPE_NAMES, TYPE_ORDER, bandName, canExtendPath, groupTitle, salesRun,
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

const bom = (source: string, target: string, type: string, qty?: number): GraphEdge =>
  edge(source, target, type, { simulated: true, ...(qty === undefined ? {} : { qty_per: qty, qty_text: `${qty} per` }) })

const group = (band: string, type: GraphNode['type'], total: number): GraphGroup =>
  ({ edge: band, band, type, shown: total, total, simulated: true })


// the cards of a chain: Sakura Pump -> GCI VT-380 -> SA-TPH-123L -> MC-CPSH-RM0002 -> RM0002 -> its supplier
const SAKURA = node('customer', '16', 'Sakura Pump', 2500000, { sub: 'Pune, Maharashtra' })
const GCI = node('product', '849', 'GCI VT-380', 8000000, { sub: 'FG00849 · Trochoid pumps' })
const SA = node('item', 'SA-TPH-123L', 'SA-TPH-123L', null, { sub: 'Pump housing sub-assembly', simulated: true })
const MC = node('item', 'MC-CPSH-RM0002', 'MC-CPSH-RM0002', null, { sub: 'Machined cover plate', simulated: true })
const RM = node('item', 'RM0002', 'RM0002', null, { sub: 'Cast iron bar 80 mm', simulated: true })


// a product as the first step: its sales bands and the BOM bands (down, its supplier, across)

// GCI -> SA: down only (its components) and its supplier / subcontractor


// 17-Dec: the page itself is now the guided chain (GraphGuided.test.tsx): the old all-bands drill of the page is
// gone, so its page tests were taken out; the rules and the drawing of these bands are still tested below.
describe('the BOM rules on the page (pure)', () => {
  it('the new types have a name, a plural, a colour of their own and an icon; BOM bands come after the sales bands', () => {
    expect(TYPE_ORDER).toEqual(expect.arrayContaining(['item', 'supplier']))
    expect(new Set(TYPE_ORDER.map((type) => TYPE_COLOURS[type])).size).toBe(TYPE_ORDER.length)
    expect([TYPE_NAMES.item, TYPE_NAMES.supplier]).toEqual(['Item', 'Supplier'])
    expect(BOM_BANDS.map(bandName)).toEqual(['Made of', 'Used in', 'Supplied by', 'Supplies', 'Shares parts with'])
    expect(BAND_ORDER.product.indexOf('MADE_OF')).toBeGreaterThan(BAND_ORDER.product.indexOf('customer'))
    expect(groupTitle('MADE_OF', 'item', 3, 3, 'MADE_OF')).toBe('Made of (3)')
    expect(groupTitle('BOUGHT', 'customer', 3, 9)).toBe('Bought · customers (top 3 of 9)')
    expect(bandTotals([group('USED_IN', 'item', 4), { edge: 'BOUGHT', type: 'customer', shown: 1, total: 7 }]))
      .toEqual({ USED_IN: 4, customer: 7 })
  })

  it('a band of the BOM is keyed by its link: a Used in band keeps its items and products together', () => {
    const data = { nodes: [MC, SA, GCI], edges: [bom(SA.id, MC.id, 'USED_IN', 1), bom(GCI.id, MC.id, 'USED_IN', 1)] }
    const bands = bandsOf(data, MC)
    expect(bands.map((band) => [band.key, band.nodes.map((n) => n.id)])).toEqual([['USED_IN', [GCI.id, SA.id]]])
    const option = buildGraphOption(data, readColours(), { center: MC.id }) as { series: { links: { edgeId?: string; lineStyle: { type?: string } }[] }[] }
    expect(option.series[0].links.filter((l) => l.edgeId).every((l) => l.lineStyle.type !== 'dashed')).toBe(true)
    expect(linkFact(GCI, data.edges[1])).toBe('1 per · INR 80 L')
  })

  it('canExtendPath: a BOM band always goes on; the sales types keep their rules within each run of sales steps', () => {
    const customer = SAKURA
    expect(canExtendPath([GCI], SA, 'open', 'MADE_OF')).toBe(true)
    expect(canExtendPath([SAKURA, GCI], SA, 'open', 'MADE_OF')).toBe(true)
    expect(canExtendPath([GCI, SA], MC, 'end', 'MADE_OF')).toBe(false)                 // the path ended
    expect(canExtendPath([GCI], customer, 'open', 'BOUGHT')).toBe(true)
    expect(canExtendPath([RM, MC, GCI], customer, 'open', 'BOUGHT')).toBe(true)        // a new run from the product
    expect(canExtendPath([RM], customer, 'open', 'BOUGHT')).toBe(false)               // an item has no sales
    expect(canExtendPath([SAKURA], customer, 'open', 'BUYS_LIKE')).toBe(false)         // old rule: a customer once
    expect(salesRun(['item', 'item', 'product', 'customer'])).toEqual(['product', 'customer'])
    expect(salesRun(['product', 'product'])).toEqual(['product'])                      // across: a new run
    expect(salesRun(['customer', 'product', 'item'])).toBeNull()
    expect(salesRun(['customer', 'sales_person'])).toEqual(['customer', 'sales_person'])
  })
})
