// The boxes around the middle card of the Knowledge graph (connectionBox.ts): what they say, where, and that it can be read.
import { describe, expect, it } from 'vitest'
import { LOOK_COLOURS, LOOK_ORDER } from '../components/graphData'
import type { GraphNode } from '../types'
import { CHIPS, CHIP_PHONE } from './acrossLayout'
import { readColours } from './chartOption'
import { boxNeed, contrast, drawBox } from './connectionBox'

const measure = (text: string, size: number, bold: boolean) => text.length * size * (bold ? 0.6 : 0.55)
const card = (label: string, box: GraphNode['box'], type: GraphNode['type'] = 'rfq'): GraphNode =>
  ({ id: `${type}:1`, type, type_name: '', key: '1', label, sub: '', amount: null, amount_text: '', box })
const RFQS = card('RFQs', { count: '301', small: 'INR 18.5 Cr' })
const LONG = ['States / countries', 'Production orders'].map((name) => card(name, { count: '1,23,456', small: '' }))
const draw = (node: GraphNode, size = CHIPS[1], theme: 'light' | 'dark' = 'light', chosen = false) => drawBox(node, size, readColours(theme), chosen, measure)

describe('a box of the connections', () => {
  it('a list: its name and amount at the left, its count big at the right and a chevron; no coloured border', () => {
    const { texts: [name, small, count], chevron, edge } = draw(RFQS)
    expect([name.text, small.text, count.text]).toEqual(['RFQs', 'INR 18.5 Cr', '301'])
    expect([name.x === small.x, name.y < small.y, name.weight, count.weight, count.size > name.size, name.size > small.size]).toEqual([true, true, 700, 700, true, true])
    expect(count.right && chevron!.x > count.x).toBe(true)
    expect(Object.values(LOOK_COLOURS)).not.toContain(edge)
  })

  it('a record: its name on one line, cut with an ellipsis when too long, its kind under it; no count, no chevron', () => {
    const made = draw(card('Sakura Pump Japan Co., Ltd. Export Division', { small: 'Customer' }, 'customer'))
    expect(made.texts.map((one) => one.text)).toEqual([expect.stringMatching(/^Sakura Pump.*…$/), 'Customer'])
    expect([made.cut, made.chevron]).toEqual([true, null])
    expect(draw(card('Japan', { small: 'State / country' })).cut).toBe(false)
    // the same lines as in a list's box
    expect(made.texts.map((one) => one.y)).toEqual(draw(RFQS).texts.slice(0, 2).map((one) => one.y))
  })

  it('an amount longer than its name stays whole too', () => {
    const node = card('RFQs', { count: '1,23,456', small: 'INR 18.5 Cr quoted' })
    for (const size of [{ w: boxNeed([node], measure), h: 62 }, CHIP_PHONE]) expect(draw(node, size).texts[1].text).toBe('INR 18.5 Cr quoted')
  })

  it('the longest list names beside a 6-digit count: whole on one line, also on a phone', () => {
    const w = boxNeed(LONG, measure)
    for (const node of LONG) for (const size of [{ w, h: 62 }, CHIP_PHONE]) {
      const { texts: [name, count], cut } = draw(node, size)
      expect([name.text, cut]).toEqual([node.label, false])
      if (size.w === w) expect(name.x + measure(name.text, name.size, true)).toBeLessThan(count.x - measure(count.text, count.size, true))
      expect(name.x + measure(name.text, name.size, true)).toBeLessThan(size.w)
    }
    expect(boxNeed([card('A record with a very long name indeed', { small: 'Part' })], measure)).toBe(0) // (cut instead)
  })

  it.each(['light', 'dark'] as const)('%s: every text 4.5:1 or more on its box, every icon 3:1 on its tile; selected: a border in its own colour, a light tint', (theme) => {
    for (const look of LOOK_ORDER) {
      const type = look in { customer: 1, product: 1, category: 1, sales_person: 1, state: 1, sale_type: 1, supplier: 1, rfq: 1, plan: 1, shipment: 1, serial: 1, ticket: 1, claim: 1, visit: 1 } ? look as GraphNode['type'] : 'item'
      const node = { ...card('Name', { count: '9', small: 'INR 1 L' }, type), ...(type === 'item' ? { item_kind: look } : {}) }
      const [usual, chosen] = [draw(node, CHIPS[0], theme), draw(node, CHIPS[0], theme, true)]
      for (const { fill, texts, tile } of [usual, chosen]) {
        for (const { colour } of texts) expect(contrast(colour, fill), look).toBeGreaterThanOrEqual(4.5)
        expect(contrast(tile.icon, tile.fill), look).toBeGreaterThanOrEqual(3)
      }
      expect(chosen.edgeWidth).toBeLessThan(2)
      expect(contrast(chosen.edge, chosen.fill), look).toBeGreaterThanOrEqual(3)
      expect(chosen.fill).not.toBe(usual.fill)
    }
  })
})
