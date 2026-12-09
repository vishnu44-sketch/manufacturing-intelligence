// Where the Knowledge graph's cards sit in 2D (09-Dec: a tree from top to bottom): the top card at the top, one band
// per kind of link under it in the order given, each band's cards in rows as many as the box is wide (wrapping),
// and the org-chart lines (trunk, gutter, a bus over each row, a drop to each linked card) never crossing a card.
import { describe, expect, it } from 'vitest'
import { type BandIn, MAX_COLUMNS, SPACING_NARROW, type Spot, cardRect, columnsFor, overlaps, treeLayout } from './graphLayout'

const TOP = { width: 300, height: 88 }
const CARD = { width: 196, height: 60 }
const bands = (...counts: number[]): BandIn[] => counts.map((cards, i) => ({ key: `b${i}`, cards, linked: cards }))

/** Every card's box (the top card's too), with its name. */
function boxes(layout: ReturnType<typeof treeLayout>) {
  return [{ id: 'top', rect: cardRect(TOP, layout.top) },
    ...layout.bands.flatMap((band) => band.cards.map((at, i) => ({ id: `${band.key}#${i}`, rect: cardRect(CARD, at) })))]
}

describe('treeLayout', () => {
  it('puts the top card at the top, in the middle, and every band under it in the order given', () => {
    const layout = treeLayout(TOP, CARD, bands(3, 2, 1), 900)
    expect(layout.top).toEqual([0, 44])
    const tops = layout.bands.map((band) => Math.min(...band.cards.map((at) => at[1])))
    expect(tops[0]).toBeGreaterThan(TOP.height)                                   // under the top card
    expect(tops).toEqual([...tops].sort((a, b) => a - b))                          // band after band, downwards
    expect(layout.bands.map((band) => band.key)).toEqual(['b0', 'b1', 'b2'])
    // each band's caption is just above its first row, at the left
    layout.bands.forEach((band) => {
      expect(band.caption[1]).toBeLessThan(Math.min(...band.cards.map((at) => at[1])) - CARD.height / 2)
      expect(band.caption[0]).toBeLessThan(Math.min(...band.cards.map((at) => at[0])) - CARD.width / 2)
    })
  })

  it('wraps a big band onto rows as wide as the box allows, left-aligned, the rows one under the other', () => {
    expect(columnsFor(900, CARD)).toBe(4)
    expect(columnsFor(1300, CARD)).toBe(MAX_COLUMNS)
    expect(columnsFor(3000, CARD)).toBe(MAX_COLUMNS)
    expect(columnsFor(200, CARD)).toBe(1)
    const layout = treeLayout(TOP, CARD, bands(10), 900)
    const [band] = layout.bands
    expect(layout.columns).toBe(4)
    expect(band.rows).toBe(3)                                                      // 4 + 4 + 2
    const ys = [...new Set(band.cards.map((at) => at[1]))]
    expect(ys).toHaveLength(3)
    expect(band.cards[4][0]).toBe(band.cards[0][0])                                // a new row starts at the left again
    expect(band.cards[4][1]).toBeGreaterThan(band.cards[0][1] + CARD.height)
    // a band with fewer cards than columns: only as wide as it needs (the grid is not wider than the biggest band)
    expect(treeLayout(TOP, CARD, bands(2), 900).columns).toBe(2)
  })

  it.each([[1, 900], [5, 900], [12, 900], [13, 1200], [25, 360], [40, 1400]])(
    '%i cards in a box %i px wide: no card lies on another (the top card too), all inside the box', (count, width) => {
      const layout = treeLayout(TOP, CARD, bands(count, 3, 1), width)
      const all = boxes(layout)
      const clashes = all.flatMap((a, i) => all.slice(i + 1).filter((b) => overlaps(a.rect, b.rect)).map((b) => `${a.id}/${b.id}`))
      expect(clashes).toEqual([])
      for (const { rect } of all) {
        expect(rect[0]).toBeGreaterThanOrEqual(layout.rect[0])
        expect(rect[2]).toBeLessThanOrEqual(layout.rect[2])
        expect(rect[3]).toBeLessThanOrEqual(layout.rect[3])
      }
      if (width >= 900) expect(layout.rect[2] - layout.rect[0]).toBeLessThanOrEqual(width) // as wide as the box at most
    })

  it('a phone: two narrow columns that fit 360 px', () => {
    const card = { width: 150, height: 56 }
    const layout = treeLayout({ width: 260, height: 80 }, card, bands(8), 336, SPACING_NARROW)
    expect(layout.columns).toBe(2)
    expect(layout.rect[2] - layout.rect[0]).toBeLessThanOrEqual(336)
  })

  it('the lines: down from the top card to the gutter, a bus over each row and a drop to each linked card only', () => {
    const layout = treeLayout(TOP, CARD, [{ key: 'p', cards: 6, linked: 5 }, { key: 'c', cards: 2, linked: 2 }], 900)
    const at = new Map<string, Spot>(layout.joints.map((joint) => [joint.id, joint.at]))
    const drops = layout.lines.filter(([, to]) => to.includes('#')).map(([, to]) => to)
    expect(drops).toEqual(['p#0', 'p#1', 'p#2', 'p#3', 'p#4', 'c#0', 'c#1'])       // not the 6th card of p ("+N more")
    expect(layout.lines[0][0]).toBe('top')
    // every line is straight across or straight down (an org chart), and never goes through a card
    const spot = (id: string): Spot => (id === 'top' ? layout.top : id.includes('#')
      ? layout.bands.find((band) => band.key === id.split('#')[0])!.cards[Number(id.split('#')[1])] : at.get(id)!)
    const cards = boxes(layout)
    for (const [from, to] of layout.lines) {
      const [a, b] = [spot(from), spot(to)]
      expect(a[0] === b[0] || a[1] === b[1], `${from} -> ${to}`).toBe(true)
      // the line's box (a hair wide) touches no card but its own two ends
      const line: [number, number, number, number] = [Math.min(a[0], b[0]) - 0.5, Math.min(a[1], b[1]) - 0.5, Math.max(a[0], b[0]) + 0.5, Math.max(a[1], b[1]) + 0.5]
      const crossed = cards.filter((card) => card.id !== from && card.id !== to && overlaps(line, card.rect)).map((card) => card.id)
      expect(crossed, `${from} -> ${to}`).toEqual([])
    }
  })

  it('only a top card: no lines, no bands', () => {
    const layout = treeLayout(TOP, CARD, [], 900)
    expect(layout.bands).toEqual([])
    expect(layout.lines).toEqual([])
    expect(layout.rect).toEqual([-150, 0, 150, 88])
  })
})
