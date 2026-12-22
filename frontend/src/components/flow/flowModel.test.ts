// 22-Dec: the shared lineage diagram's pure parts - direction, path, grouping (at most 60 cards), ports, layout.
import { describe, expect, it } from 'vitest'
import {
  CARD_H, CARD_W, type FlowGraph, type FlowItem, GAP_X, MOST_CARDS, PORTS_SHOWN, byDirection, cardHeight, groupItems, layout,
  pathThrough, reach, shownPorts,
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
