// 23-Dec (owner: a machined part was taken for a raw material): every item says what it is - its own colour, icon and
// name in the legend, the lists, the chips and the 2D cards - and every group what it holds. And while a card's
// connections are shown, its numbers are those of the connections, not the chain's (it said 524 products, the heading 591).
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { readColours } from '../charts/chartOption'
import { LOOK_ICONS } from '../charts/graphLook'
import { buildGraphOption, nodeTip, topLines } from '../charts/graphOption'
import { PERIOD, PUMP, SAKURA, SELLERS, TROCHOID, acrossReplies, lifecycleUrl, node, nodeUrl, reply } from '../test/acrossReplies'
import { fakeFetch } from '../test/fakeFetch'
import { graphs, lastGraph } from '../test/fakeForceGraph'
import { renderAt } from '../test/render'
import type { GraphEdge, GraphNode, GraphNodeReply } from '../types'
import { acrossView, byCategory, findWords } from './graphAcrossData'
import { type GraphLook, LOOK_COLOURS, LOOK_NAMES, guidedAddress, kindLine, lookOf, nameOf, subOf } from './graphData'
import GraphPage from './GraphPage'
import { colourOf } from './traceData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('3d-force-graph', () => import('../test/fakeForceGraph'))

const paint = new Proxy({ measureText: () => ({ width: 60 }) } as Record<string, unknown>, {
  get: (target, name) => (name in target ? target[name as string] : () => {}),
  set: () => true,
})
beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(((kind: string) =>
    (kind === '2d' ? paint : kind.startsWith('webgl') ? { getExtension: () => ({ loseContext: () => {} }) } : null)) as never)
})
afterEach(() => { graphs.length = 0 })

const item = (key: string, label: string, stored: string, kind: GraphLook) =>
  node('item', key, label, { sub: `${key} · ${LOOK_NAMES[kind]}`, item_type: stored, item_kind: kind, type_name: LOOK_NAMES[kind], stage: 'bom' })
const CASING = item('RM0006', 'Casing FC200', 'Raw stock', 'raw_material')
const MACHINED = item('MC-TPCS-RM0006', 'Machined pump casing', 'Machined component', 'machined_part')
const BEARING = item('PP-BRG-L', 'Ball bearing', 'Purchased part', 'purchased_part')
const HEAD = item('SA-TPH-102M', 'Pump head', 'Subassembly', 'assembly')
const TAPE = item('CO00001', 'Packing tape', 'Consumable', 'consumable')
const KINDS: [GraphNode, GraphLook][] = [[CASING, 'raw_material'], [MACHINED, 'machined_part'], [BEARING, 'purchased_part'],
  [HEAD, 'assembly'], [TAPE, 'consumable']]

/** The connections of a card: [edge, the group's heading, its kinds in all, the cards sent]. */
function connections(anchor: GraphNode, bands: [string, string, Record<string, number>, GraphNode[]][]): GraphNodeReply {
  const edges: GraphEdge[] = bands.flatMap(([type, , , cards]) => cards.map((card) => (
    { id: `${anchor.id}|${type}|${card.id}`, source: anchor.id, target: card.id, type })))
  const groups: GraphNodeReply['groups'] = bands.map(([edge, title, kinds, cards]) => ({ edge, band: edge, title, kinds, shown: cards.length,
    type: new Set(cards.map((card) => card.type)).size === 1 ? cards[0].type : 'item', total: Object.values(kinds).reduce((a, b) => a + b, 0) }))
  return { node: anchor, period: PERIOD, neighbours: bands.flatMap((band) => band[3]), edges, groups, notes: [] }
}

describe('what a card is', () => {
  it.each(KINDS)('case %#: a look by its kind or (an older reply) its stored type, never by its code', (card, look) => {
    expect(lookOf(card)).toBe(look)
    expect(lookOf({ ...card, item_kind: undefined })).toBe(look)
    expect(lookOf({ ...card, item_kind: undefined, item_type: undefined })).toBe('item')
    expect(nameOf({ ...card, type_name: 'Item' })).toBe(LOOK_NAMES[look])
    expect(subOf(card)).toBe(card.key) // the kind is not said twice
    expect(kindLine(card).startsWith(`${LOOK_NAMES[look]} - `)).toBe(true)
  })

  it('a subcontractor is not a supplier, an actual build not the planned one; other types stay as they are', () => {
    expect(lookOf(node('supplier', 'SUB01', 'Heat treater', { item_type: 'Subcontractor' }))).toBe('subcontractor')
    expect(lookOf(node('supplier', 'SUP01', 'Mills', { item_type: 'Supplier' }))).toBe('supplier')
    expect(lookOf(node('plan', 'PO-1', 'PO-1', { view: 'actual' }))).toBe('actual_build')
    expect(lookOf(node('plan', 'PO-1', 'PO-1', { view: 'pre_plan' }))).toBe('plan')
    expect(lookOf(PUMP)).toBe('product')
    expect(kindLine(MACHINED)).toBe('Machined part - made here from raw material')
    expect(kindLine(BEARING)).toContain('bought')
    expect(kindLine(SAKURA)).toBe('')
    expect(colourOf('machined_part')).toBe(LOOK_COLOURS.machined_part) // the trace's ranking too
  })

  it('the 2D view: the legend and the cards by kind, with their colours and icons; no "Item"', () => {
    const cards = KINDS.map(([card]) => card)
    const option = buildGraphOption({ nodes: [PUMP, ...cards], edges: cards.map((card) => (
      { id: card.id, source: PUMP.id, target: card.id, type: 'MADE_OF' })) }, readColours(), { center: PUMP.id, width: 1100, height: 700 }) as any
    const looks: GraphLook[] = ['product', 'assembly', 'machined_part', 'purchased_part', 'raw_material', 'consumable']
    expect(option.legend[0].data).toEqual(looks.map((look) => ({ name: LOOK_NAMES[look], icon: `path://${LOOK_ICONS[look]}` })))
    for (const [card, look] of KINDS) {
      const picture = decodeURIComponent(option.series[0].data.find((one: any) => one.id === card.id).symbol)
      expect(picture).toContain(`fill="${LOOK_COLOURS[look]}"`)
      expect(picture).toContain(LOOK_ICONS[look])
      expect(nodeTip(card)).toContain(LOOK_NAMES[look])
    }
    expect(topLines(MACHINED)[0]).toBe('Machined part · MC-TPCS-RM0006')
  })
})

describe('the headings of the connections', () => {
  const titles = (answer: GraphNodeReply) => acrossView(answer, answer.node.id).groups.map((group) => [group.title, group.link, group.looks])

  it('a machined part, a raw material, a purchased part, an assembly and a product say what each group holds', () => {
    expect(titles(connections(MACHINED, [['MADE_OF', 'Made from raw material', { raw_material: 1 }, [CASING]],
      ['USED_IN', 'Used in assemblies', { assembly: 285 }, [HEAD]]])))
      .toEqual([['Made from raw material', '', ['raw_material']], ['Used in assemblies', '', ['assembly']]])
    expect(titles(connections(CASING, [['USED_IN', 'Made into machined parts', { machined_part: 2 }, [MACHINED]]])))
      .toEqual([['Made into machined parts', '', ['machined_part']]])
    // a mix: one group, a mark for each kind
    expect(titles(connections(BEARING, [['USED_IN', 'Used in products and assemblies', { product: 3, assembly: 2 }, [PUMP, HEAD]]])))
      .toEqual([['Used in products and assemblies', '', ['product', 'assembly']]])
    // of all its cards, also those not sent
    expect(titles(connections(HEAD, [['MADE_OF', 'Parts it contains', { machined_part: 4, purchased_part: 3, consumable: 1 }, [MACHINED]]])))
      .toEqual([['Parts it contains', '', ['machined_part', 'purchased_part', 'consumable']]])
    expect(titles(connections(PUMP, [['MADE_OF', 'Parts it contains', { assembly: 1 }, [HEAD]]])))
      .toEqual([['Parts it contains', '', ['assembly']]])
  })

  it('many products by category keep the heading; the search box names the kinds', () => {
    const answer = connections(BEARING, [['USED_IN', 'Used in products', { product: 60 }, [PUMP]]])
    answer.groups[0].categories = [{ key: 'GCI', label: 'GCI', products: 60, amount: null, amount_text: '' }]
    const [group] = byCategory(acrossView(answer, BEARING.id), answer, BEARING.id).groups
    expect([group.title, group.looks]).toEqual(['Used in products, by category', ['category']])
    const used = connections(MACHINED, [['USED_IN', 'Used in assemblies', { assembly: 9 }, [HEAD]]])
    expect(findWords(acrossView(used, MACHINED.id).groups)).toBe('Find an assembly…')
  })
})

/** The page in 3D at these steps. */
function open3d(steps: GraphNode[], extra: Parameters<typeof acrossReplies>[0]) {
  fakeFetch(acrossReplies(extra))
  window.localStorage.setItem('mi.graphView', '3d')
  return renderAt(guidedAddress(steps.map((step) => step.id)), <GraphPage />)
}
const panel = () => screen.getByRole('complementary', { name: 'Node details' })
const marks = (box: Element) => [...box.querySelectorAll('[data-look]')].map((one) => one.getAttribute('data-look'))

describe('on the page', () => {
  it('a machined part: the panel says what it is; its raw material and its assembly have their own mark, in the legend too', async () => {
    open3d([MACHINED], { [lifecycleUrl([MACHINED])]: { body: reply([MACHINED], 'RAW_MATERIAL', [CASING]) },
      [nodeUrl(MACHINED)]: { body: connections(MACHINED, [['MADE_OF', 'Made from raw material', { raw_material: 1 }, [CASING]],
        ['USED_IN', 'Used in assemblies', { assembly: 285 }, [HEAD]]]) } })
    fireEvent.click(await screen.findByRole('button', { name: 'Show connections' }))
    const made = await within(panel()).findByRole('region', { name: 'Made from raw material' })
    expect(within(panel()).getByText('Machined part - made here from raw material')).toBeInTheDocument()
    expect(marks(made)).toEqual(['raw_material', 'raw_material']) // the heading's mark and the card's
    const used = within(panel()).getByRole('region', { name: 'Used in assemblies' })
    expect(marks(used)).toEqual(['assembly', 'assembly'])
    expect(used).toHaveTextContent('1 of 285')
    const legend = () => document.querySelector('.graph3d [role="img"] > [aria-hidden="true"]') as HTMLElement
    await waitFor(() => expect(marks(legend())).toEqual(['assembly', 'machined_part', 'raw_material']))
    expect(legend()).toHaveTextContent('AssemblyMachined partRaw material')
    const graph = lastGraph()
    expect(graph.props.nodeColor(graph.node(HEAD.id))).toBe(LOOK_COLOURS.assembly)
  })

  it('the same numbers opened through a chain and directly; Back to chain brings the chain\'s own back', async () => {
    const chained = { ...TROCHOID, sub: '5596 lines · 524 products', amount: null, amount_text: '' }
    const link = (card: GraphNode, type: string): GraphEdge => ({ id: `${type}|${card.id}`, source: card.id, target: TROCHOID.id, type,
      amount: 1000, amount_text: '1,000.00' })
    const answer: GraphNodeReply = { node: { ...TROCHOID, sub: '591 products' }, period: PERIOD, notes: [], neighbours: [PUMP, SAKURA, SELLERS[0]],
      edges: [link(PUMP, 'IN_CATEGORY'), link(SAKURA, 'BOUGHT'), link(SELLERS[0], 'HANDLED_BY')],
      groups: [{ edge: 'IN_CATEGORY', type: 'product', shown: 1, total: 591 }, { edge: 'BOUGHT', type: 'customer', shown: 1, total: 2493 },
        { edge: 'HANDLED_BY', type: 'sales_person', shown: 1, total: 30 }] }
    const facts = { top_facts: [{ label: 'BOM products', value: '524', source: 'simulated' }] }
    const seen: string[] = []
    for (const steps of [[SELLERS[0], chained], [chained]]) {
      open3d(steps, { [lifecycleUrl(steps)]: { body: reply(steps, 'PRODUCTS', [PUMP], facts) }, [nodeUrl(TROCHOID)]: { body: answer } })
      fireEvent.click(await screen.findByRole('button', { name: 'Show connections' }))
      expect(await within(panel()).findByRole('region', { name: 'Products' })).toHaveTextContent('1 of 591')
      const names = within(panel()).getAllByRole('region').map((one) => one.getAttribute('aria-label'))
      expect(names.filter((one) => ['Products', 'Customers', 'Sales people'].includes(one ?? ''))).toEqual(['Products', 'Customers', 'Sales people'])
      const details = within(panel()).getByRole('region', { name: 'Top card details' })
      expect(details).toHaveTextContent('591 products')
      expect(details).toHaveTextContent('Customers2,493')
      expect(details).not.toHaveTextContent('524') // nothing of the chain's count
      expect(screen.getByText(/Connections of Trochoid pumps: 3 of 3,114 cards/)).toBeInTheDocument()
      await waitFor(() => expect(lastGraph().node(TROCHOID.id).node).toMatchObject({ sub: '591 products', amount: TROCHOID.amount })) // the centre card
      seen.push((details.textContent ?? '').replace('All its connections, not only those within the chain', ''))
      expect((details.textContent ?? '').includes('not only those within the chain')).toBe(steps.length > 1)
      if (steps.length > 1) {
        fireEvent.click(screen.getByRole('button', { name: 'Back to chain' }))
        await waitFor(() => expect(within(panel()).getByRole('region', { name: 'Top card details' })).toHaveTextContent('5596 lines · 524 products'))
        expect(panel()).toHaveTextContent('BOM products524')
        await waitFor(() => expect(lastGraph().node(TROCHOID.id).node).toMatchObject({ sub: '5596 lines · 524 products', amount: null }))
      }
      cleanup()
    }
    expect(seen[0]).toBe(seen[1])
  })
})
