// 22-Dec: the shared lineage diagram's pure parts - direction, path, grouping (at most 60 cards), ports, layout.
import { describe, expect, it } from 'vitest'
import {
  CARD_H, CARD_W, type FlowGraph, type FlowItem, type FlowLink, GAP_X, MOST_CARDS, PORTS_SHOWN, byDirection, cardHeight,
  columnPath, failedPath, groupItems, layout, pathThrough, portIndex, portKey, portsByItem, reach, shownPairs, shownPorts,
} from './flowModel'

const item = (id: string, stage: number, more: Partial<FlowItem> = {}): FlowItem =>
  ({ id, type: 'table', label: id, stage, status: 'normal', ...more })
const link = (from: string, to: string) => ({ id: `${from}>${to}`, from, to, status: 'normal' as const })

// file -> a -> b -> c ; a -> x (a side branch) ; y -> b
const GRAPH: FlowGraph = {
  start: 'b',
  items: [item('file', 0), item('a', 1), item('x', 2), item('b', 2), item('y', 1), item('c', 3)],
  links: [link('file', 'a'), link('a', 'b'), link('b', 'c'), link('a', 'x'), link('y', 'b')],
  portLinks: [],
  stages: [{ rank: 0, label: 'Files' }, { rank: 1, label: 'Bronze' }, { rank: 2, label: 'Silver' }, { rank: 3, label: 'Gold' }],
}

describe('lineage diagram: direction and path', () => {
  it('reaches backward and forward', () => {
    expect([...reach('b', GRAPH.links, 'before')].sort()).toEqual(['a', 'file', 'y'])
    expect([...reach('b', GRAPH.links, 'after')]).toEqual(['c'])
  })

  it('Backward / Forward / Both keep the start and that side only', () => {
    expect(byDirection(GRAPH, 'backward').items.map((i) => i.id).sort()).toEqual(['a', 'b', 'file', 'y'])
    expect(byDirection(GRAPH, 'forward').items.map((i) => i.id).sort()).toEqual(['b', 'c'])
    expect(byDirection(GRAPH, 'forward').links).toEqual([link('b', 'c')])
    expect(byDirection(GRAPH, 'both')).toBe(GRAPH)
  })

  it('the path through an item is where it came from and where it went - not side branches', () => {
    const p = pathThrough('b', GRAPH.links)
    expect([...p.ids].sort()).toEqual(['a', 'b', 'c', 'file', 'y'])
    expect([...p.links].sort()).toEqual(['a>b', 'b>c', 'file>a', 'y>b'])
    expect(p.ids.has('x')).toBe(false)
  })
})

describe('lineage diagram: never more than about 60 cards', () => {
  const many: FlowGraph = {
    start: 's',
    items: [item('s', 0), ...Array.from({ length: 152 }, (_, n) => item(`p${n}`, 1, n === 7 ? { status: 'failed' } : {}))],
    links: Array.from({ length: 152 }, (_, n) => link('s', `p${n}`)),
    portLinks: [],
    stages: [{ rank: 0, label: 'Lots' }, { rank: 1, label: 'Pumps' }],
  }

  it('folds a big stage into one group card that keeps the start and the problems', () => {
    const g = groupItems(many, new Set())
    expect(g.items.length).toBeLessThanOrEqual(MOST_CARDS)
    const group = g.items.find((i) => i.group)!
    expect(group.label).toBe('148 items')
    expect(g.items.map((i) => i.id)).toEqual(expect.arrayContaining(['s', 'p7']))
    expect(g.links.filter((l) => l.to === group.id)).toHaveLength(1) // the links to its items are one link now
  })

  it('a small graph is left as it is; an opened group shows its items', () => {
    expect(groupItems(GRAPH, new Set())).toBe(GRAPH)
    expect(groupItems(many, new Set([1])).items).toHaveLength(153)
  })
})

describe('lineage diagram: cards and layout', () => {
  it('an opened card shows its problem and linked rows first, at most 12', () => {
    const ports = Array.from({ length: 20 }, (_, n) => ({ id: `c${n}`, label: `c${n}`, status: (n === 15 ? 'failed' : 'normal') as 'failed' | 'normal' }))
    const shown = shownPorts(item('t', 0, { ports }), new Set(['c9']))
    expect(shown).toHaveLength(PORTS_SHOWN)
    expect(shown.slice(0, 2).map((p) => p.id)).toEqual(['c15', 'c9'])
    expect(cardHeight(item('t', 0, { ports }), false, 12)).toBe(CARD_H)
    expect(cardHeight(item('t', 0, { ports }), true, 12)).toBeGreaterThan(CARD_H + 12 * 20)
  })

  it('stages are fixed columns left to right; the start comes first in its column', () => {
    const { at, columns } = layout(GRAPH, () => CARD_H)
    expect(columns.map((c) => c.rank)).toEqual([0, 1, 2, 3])
    expect(at.get('file')!.x).toBe(0)
    expect(at.get('c')!.x).toBe(3 * (CARD_W + GAP_X))
    expect(at.get('b')!.y).toBeLessThan(at.get('x')!.y) // the start first in the Silver column
    expect(at.get('c')!.y).toBe(-CARD_H / 2) // a single card sits on the middle line
  })
})

// 22-Dec owner (2): a failed row followed downstream (red), one row's full lineage (hover), red rows shown first
describe('lineage diagram: column paths', () => {
  const port = (id: string, status: 'failed' | 'normal' = 'normal') => ({ id, label: id, status })
  const pl = (from: string, fromPort: string, to: string, toPort: string): FlowLink =>
    ({ id: `${from}|${fromPort}>${to}|${toPort}`, from, to, fromPort, toPort, status: 'normal' })
  // file.Id -> brz.id (failed) -> slv.id -> dim.id -> pbi.Id ; brz.id -> ord.dist_id ; brz.name -> slv.name ; file.Name -> brz.name
  const COLS: FlowGraph = {
    start: 'slv',
    items: [
      item('file', 0, { ports: [port('Id'), port('Name')] }),
      item('brz', 1, { ports: [port('id', 'failed'), port('name')] }),
      item('slv', 2, { ports: [port('id'), port('name')] }),
      item('ord', 2, { ports: [port('dist_id'), port('total')] }),
      item('dim', 3, { ports: [port('id'), port('name')] }),
      item('pbi', 4, { ports: [port('Id')] }),
    ],
    links: [link('file', 'brz'), link('brz', 'slv'), link('brz', 'ord'), link('slv', 'dim'), link('dim', 'pbi')],
    portLinks: [pl('file', 'Id', 'brz', 'id'), pl('file', 'Name', 'brz', 'name'), pl('brz', 'id', 'slv', 'id'),
      pl('brz', 'id', 'ord', 'dist_id'), pl('brz', 'name', 'slv', 'name'), pl('slv', 'id', 'dim', 'id'), pl('dim', 'id', 'pbi', 'Id')],
    stages: [],
  }

  it('red: a failed row followed downstream through every card to the end, not upstream, not other rows', () => {
    const red = failedPath(COLS)
    expect([...red.ports].sort()).toEqual(
      [portKey('brz', 'id'), portKey('dim', 'id'), portKey('ord', 'dist_id'), portKey('pbi', 'Id'), portKey('slv', 'id')].sort())
    expect(red.links).toEqual(new Set(['brz|id>slv|id', 'brz|id>ord|dist_id', 'slv|id>dim|id', 'dim|id>pbi|Id']))
    expect(red.pairs).toEqual(new Set(['brz>slv', 'brz>ord', 'slv>dim', 'dim>pbi']))
    expect(red.items.has('file')).toBe(false)
    expect(portsByItem(red).get('slv')).toEqual(new Set(['id']))
    expect(failedPath({ ...COLS, items: COLS.items.map((i) => ({ ...i, ports: i.ports?.map((p) => ({ ...p, status: 'normal' as const })) })) }).ports.size).toBe(0)
  })

  it('hover: one row\'s lineage upstream and downstream, without side branches', () => {
    const index = portIndex(COLS.portLinks)
    const p = columnPath('slv', 'id', index)
    expect([...p.ports].sort()).toEqual([portKey('brz', 'id'), portKey('dim', 'id'), portKey('file', 'Id'), portKey('pbi', 'Id'), portKey('slv', 'id')].sort())
    expect(p.links.has('brz|id>ord|dist_id')).toBe(false) // a side branch of brz.id
    expect(p.items).toEqual(new Set(['file', 'brz', 'slv', 'dim', 'pbi']))
    const name = columnPath('slv', 'name', index)
    expect(name.links).toEqual(new Set(['brz|name>slv|name', 'file|Name>brz|name']))
    expect(columnPath('ord', 'total', index).ports).toEqual(new Set([portKey('ord', 'total')]))
  })

  it('a path\'s card pairs as the drawn cards join them (a folded item is its group card)', () => {
    const items = [item('a', 0), { ...item('group:1', 1), group: ['b', 'c'] }, item('d', 2)]
    expect(shownPairs(new Set(['a>b', 'b>c', 'c>d']), items)).toEqual(new Set(['a>group:1', 'group:1>d']))
    const plain = new Set(['a>b'])
    expect(shownPairs(plain, [item('a', 0), item('b', 1)])).toBe(plain)
  })

  it('an opened card shows the red rows right after the failed ones, before the "+ N more" cut', () => {
    const ports = Array.from({ length: 20 }, (_, n) => ({ id: `c${n}`, label: `c${n}`, status: (n === 15 ? 'failed' : 'normal') as 'failed' | 'normal' }))
    const shown = shownPorts(item('t', 0, { ports }), new Set(['c1', 'c2']), new Set(['c19', 'c18']))
    expect(shown.slice(0, 3).map((p) => p.id)).toEqual(['c15', 'c18', 'c19'])
    expect(shown).toHaveLength(PORTS_SHOWN)
  })

  it('"+ N more columns" clicked: every row, failed and red still first; the card grows with its rows', () => {
    const ports = Array.from({ length: 20 }, (_, n) => ({ id: `c${n}`, label: `c${n}`, status: (n === 15 ? 'failed' : 'normal') as 'failed' | 'normal' }))
    const all = shownPorts(item('t', 0, { ports }), new Set(), new Set(['c19']), true)
    expect(all).toHaveLength(20)
    expect(all.slice(0, 2).map((p) => p.id)).toEqual(['c15', 'c19'])
    const t = item('t', 0, { ports })
    expect(cardHeight(t, true, 20) - cardHeight(t, true, PORTS_SHOWN)).toBe((20 - PORTS_SHOWN) * (cardHeight(t, true, 2) - cardHeight(t, true, 1)))
  })
})
