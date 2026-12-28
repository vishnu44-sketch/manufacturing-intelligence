// 23-Dec: where the cards of Show connections stand (Graph3D): pure px, no three.js. Every card is one CHIP - its disc
// on the left, its name (up to two lines) and its numbers beside it - of one size, so the bands are tidy grids:
// acrossLayout puts the bands around the anchor, acrossPicture picks the chip size and the height of the drawing.
// While the connections are shown everything in the drawing (chips, headings, tiles, the anchor's card) has a size in
// the graph's own units, not on the screen: when the camera must stand further back all of it shrinks together, so
// what does not overlap here never overlaps on the screen, at any zoom.
import { searchWords } from '../components/graphAcrossData'

/** 22-Dec: the cards across one card: the anchor (a card of the drawing), the ids of the cards beside it and their
 *  bands (each drawn as its own column with a heading; none given: one band per card type). */
export interface Across3D {
  anchor: string
  ids: string[]
  groups?: AcrossGroup3D[]
}

/** One band across the anchor: its heading ('Customers') and its cards' ids, in their order. 23-Dec: how many there
 *  are in all (total: 'Customers · 5 of 14'), and how many its "+N more" tile adds (more; none or 0: no tile). */
export interface AcrossGroup3D {
  title: string
  ids: string[]
  look?: string // 23-Dec: what its cards are, all the same (graphData.lookOf); 'item' (a neutral grey): a mix
  key?: string
  total?: number
  more?: number
  left?: number // a full band: this many are only found by the search (said in its heading)
  back?: string // an open list: the words of a tile before its cards that goes back to all lists ('All categories')
  all?: number // 28-Dec: the number in its heading when its cards are lists ('RFQs · 900': Won, Lost, Open)
}

/** 23-Dec: a band's heading: 'Customers · 5 of 14' while some are not shown, else 'Customers · 14'. */
export function acrossCaption(group: AcrossGroup3D): string {
  if (group.all !== undefined) return `${group.title} · ${group.all.toLocaleString('en-IN')}`
  const count = group.ids.length
  return `${group.title} · ${count.toLocaleString('en-IN')}${(group.total ?? 0) > count ? ` of ${(group.total as number).toLocaleString('en-IN')}` : ''}${group.left ? ` · ${searchWords(group.left)}` : ''}`
}

/** 23-Dec: the id start of a band's "+5 more" tile - a dashed card in the drawing, no node of the graph: a click asks
 *  for the next cards; no details, not in the legend, the counts or the text for screen readers. */
export const MORE = 'more|'
/** ... and of the "All categories" tile of an open category. */
export const BACK = 'back|'

/** The id of a band's "+N more" tile. */
export function moreId(group: AcrossGroup3D): string {
  return `${MORE}${group.key ?? group.title}`
}

export function backId(group: AcrossGroup3D): string {
  return `${BACK}${group.key ?? group.title}`
}

/** What one node takes, in px around its middle (y up): side = half its width, up / down = above / under its middle. */
export interface Room {
  side: number
  up: number
  down: number
}

export const FIT_PAD = 24 // px kept free around the nodes and their cards, in the first picture and after Fit
export const ZOOM_ROOM = 28 // px more on the right: the zoom buttons stand there
const ACROSS_COL_GAP = 12 // px between two cards side by side
const ACROSS_ROW_GAP = 8 // px between two rows of cards
const ACROSS_BLOCK_GAP = 22 // px between two bands, one above the other
export const ACROSS_HEAD = 20 // px: a band's heading line, above its cards
const ACROSS_TRUNK = 60 // px between the anchor (its disc or card) and the bands: the trunks run there
/** 24-Dec: a band's one line from the anchor ends in a small dot this far before the band's heading, at the heading's
 *  height (no box around the band, no line to a card): it runs only in the room between the anchor and the bands. */
export const ACROSS_JOIN = 11
/** The chips' sizes, the one with the longest names first. */
export const CHIPS = [{ w: 216, h: 56 }, { w: 184, h: 56 }]
/** 24-Dec: with room to spare the camera comes this much nearer at most: the cards up to 1 / ZOOM_IN times as big. */
export const ZOOM_IN = 0.8
export const MORE_SIZE = { w: 92, h: 34 } // px: the tiles
export const BACK_SIZE = { w: 128, h: 34 }
const TALL = 1000 // px: the drawing on the page grows up to this for its cards in full size ...
const TALLEST = 1700 // ... and past it only while they would be smaller than SMALLEST
const SMALLEST = 0.8
// 28-Dec: a product has up to 12 groups and the page scrolls: the card in the middle stays in sight, near the top
const MIDDLE_DOWN = 340

/** One card across, in px: its width (disc or card, the wider), above and under its middle (as Room). */
export interface AcrossCard {
  w: number
  up: number
  down: number
}

/** Where the cards across go, in px from the anchor's middle (y up): each card's middle, each band's heading (its
 *  left end, its line's middle) and junction (24-Dec: the end of the band's line - just before its heading, on the
 *  anchor's side, at the heading's height), the box around all of them with the anchor, and how much too big that
 *  box is for the drawing (scale <= 1: it fits). */
export interface AcrossPlan {
  spots: Map<string, { x: number; y: number }>
  heads: { caption: string; x: number; y: number; width: number; band: number }[]
  junctions: { x: number; y: number; band: number }[]
  box: { left: number; right: number; top: number; bottom: number }
  scale: number
}

/** 22-Dec: the cards across their anchor (px, the anchor at 0, 0): each band one block - its heading on top, its
 *  cards in rows under it (each column as wide as the band's widest card and ACROSS_COL_GAP, each row as tall as
 *  the tallest card and ACROSS_ROW_GAP; at least as wide as its heading), the blocks one above the other right of
 *  the anchor (ACROSS_TRUNK px clear of it), the stack centred on the anchor's row. When that does not fit the
 *  drawing (less FIT_PAD), each next band goes on the shorter side (right or left of the anchor). Of every number of
 *  columns tried, the layout that fits (one side first), else the one that is the least too big. Each band's
 *  junction sits ACROSS_JOIN px before its block on the anchor's side, at its heading's height: the trunks (anchor to
 *  junction) stay between the anchor and the blocks and pass no card and no words. A band left of the anchor has its
 *  heading at its right end (next to its junction). 23-Dec: a band with more has its tile (moreId, its size in cards
 *  too) after its last card. 24-Dec: a tile stands at the left of its place (right after the card before it, not in the
 *  middle of an empty place). 28-Dec: view.middle = the anchor at most this far under the top of its bands. */
export function acrossLayout(groups: AcrossGroup3D[], cards: Map<string, AcrossCard>, anchor: Room,
  view: { width: number; height: number; middle?: number }, headWidth: (caption: string) => number): AcrossPlan {
  const bands = groups.filter((group) => group.ids.length > 0).map((group, band) => {
    const ids = [...(group.back ? [backId(group)] : []), ...group.ids, ...(group.more ? [moreId(group)] : [])]
    const sizes = ids.map((id) => cards.get(id) ?? { w: 0, up: 0, down: 0 })
    const caption = acrossCaption(group)
    return { ids, band, caption, head: headWidth(caption), w: Math.max(...sizes.map((one) => one.w)),
      up: Math.max(...sizes.map((one) => one.up)), down: Math.max(...sizes.map((one) => one.down)) }
  })
  const empty: AcrossPlan = { spots: new Map(), heads: [], junctions: [], scale: 0,
    box: { left: -anchor.side, right: anchor.side, top: anchor.up, bottom: -anchor.down } }
  if (!bands.length) return empty
  const up = Math.max(...bands.map((band) => band.up))
  const rowH = up + Math.max(...bands.map((band) => band.down)) + ACROSS_ROW_GAP
  const inner = anchor.side + ACROSS_TRUNK // how far from the anchor's middle the blocks start
  const roomW = Math.max(1, view.width - 2 * FIT_PAD)
  const roomH = Math.max(1, view.height - 2 * FIT_PAD)
  const laid = (sides: number, most: number): AcrossPlan => {
    const blocks = bands.map((band) => {
      const rows = Math.ceil(band.ids.length / most)
      const cols = Math.ceil(band.ids.length / rows)
      const pitch = band.w + ACROSS_COL_GAP
      return { band, rows, cols, pitch, width: Math.max(cols * pitch - ACROSS_COL_GAP, band.head), height: ACROSS_HEAD + rows * rowH - ACROSS_ROW_GAP }
    })
    const stacks: (typeof blocks)[] = [[], []]
    const tall = [0, 0]
    for (const block of blocks) {
      const side = sides === 1 || tall[0] <= tall[1] ? 0 : 1
      tall[side] += (stacks[side].length ? ACROSS_BLOCK_GAP : 0) + block.height
      stacks[side].push(block)
    }
    const plan: AcrossPlan = { spots: new Map(), heads: [], junctions: [], scale: 0, box: { ...empty.box } }
    stacks.forEach((stack, side) => {
      const sign = side === 0 ? 1 : -1
      let y = Math.min(tall[side] / 2, view.middle ?? Infinity)
      for (const block of stack) {
        const left = sign > 0 ? inner : -inner - block.width
        const firstRow = y - ACROSS_HEAD - up
        const headY = y - ACROSS_HEAD / 2
        plan.heads.push({ caption: block.band.caption, x: sign > 0 ? left : left + block.width - block.band.head, y: headY, width: block.band.head, band: block.band.band })
        block.band.ids.forEach((id, i) => {
          const tile = id.startsWith(MORE) || id.startsWith(BACK)
          const wide = tile ? Math.min(cards.get(id)?.w ?? block.band.w, block.band.w) : block.band.w // (a tile is narrower than a card)
          plan.spots.set(id, { x: left + wide / 2 + (i % block.cols) * block.pitch, y: firstRow - Math.floor(i / block.cols) * rowH })
        })
        plan.junctions.push({ x: sign * (inner - ACROSS_JOIN), y: headY, band: block.band.band })
        const box = plan.box
        plan.box = { left: Math.min(box.left, left), right: Math.max(box.right, left + block.width),
          top: Math.max(box.top, y), bottom: Math.min(box.bottom, y - block.height) }
        y -= block.height + ACROSS_BLOCK_GAP
      }
    })
    plan.junctions.sort((a, b) => a.band - b.band)
    plan.heads.sort((a, b) => a.band - b.band)
    plan.scale = Math.max((plan.box.right - plan.box.left) / roomW, (plan.box.top - plan.box.bottom) / roomH)
    return plan
  }
  let best: { plan: AcrossPlan; sides: number } | null = null
  const most = Math.max(...bands.map((band) => band.ids.length))
  for (const sides of [1, 2]) {
    for (let cols = 1; cols <= most; cols++) {
      const plan = laid(sides, cols)
      const fits = plan.scale <= 1
      const bestFits = best ? best.plan.scale <= 1 : false
      // one that fits beats one that does not; of two that fit, one side first, then the one with the most room
      // left around it (its shape nearest the drawing's); of two that do not, the less too big
      const better = !best || (fits && !bestFits)
        || (fits && bestFits && (sides < best.sides || (sides === best.sides && plan.scale < best.plan.scale)))
        || (!fits && !bestFits && plan.scale < best.plan.scale)
      if (better) best = { plan, sides }
    }
  }
  return best?.plan ?? empty
}

/** The connections' picture: the chips' size, the drawing's height and the places in it. */
export interface AcrossPicture {
  chip: { w: number; h: number }
  height: number
  plan: AcrossPlan
}

/** Each card's room for one chip size, the tiles' too. */
export function chipSizes(groups: AcrossGroup3D[], chip: { w: number; h: number }): Map<string, AcrossCard> {
  const of = ({ w, h }: { w: number; h: number }): AcrossCard => ({ w, up: h / 2, down: h / 2 })
  return new Map(groups.flatMap((group) => [...group.ids.map((id) => [id, of(chip)] as [string, AcrossCard]),
    [moreId(group), of(MORE_SIZE)], [backId(group), of(BACK_SIZE)]]))
}

/** The best picture for a drawing this wide: at `height` when every card fits in full size, else as much taller as they
 *  need, up to TALL (screen: full screen - never taller for that). Only when the cards would still be smaller than
 *  SMALLEST it grows up to TALLEST (the page scrolls); past that the camera stands further back and all shrink alike. */
export function acrossPicture(groups: AcrossGroup3D[], anchor: Room, view: { width: number; height: number; screen?: boolean },
  headWidth: (caption: string) => number): AcrossPicture {
  const width = view.width - ZOOM_ROOM
  const at = (chip: { w: number; h: number }, height: number): AcrossPicture =>
    ({ chip, height, plan: acrossLayout(groups, chipSizes(groups, chip), anchor,
      { width, height, middle: view.screen ? undefined : MIDDLE_DOWN }, headWidth) })
  // the lowest drawing from `from` to `to` px where the cards are at most `enough` too big, else where they are the least
  const grow = (first: AcrossPicture, to: number, enough: number): AcrossPicture => {
    let best = first
    for (let height = first.height + 30; best.plan.scale > enough && height < to + 30; height += 30) {
      const next = at(first.chip, Math.min(height, to))
      if (next.plan.scale < best.plan.scale - 0.005) best = next // (too wide, not too tall: more height does not help)
    }
    return best
  }
  /** The first chip size (the longest names) with which it fits, else the one with the biggest cards. */
  const pick = (tries: AcrossPicture[], enough: number) => tries.find((one) => one.plan.scale <= enough)
    ?? tries.reduce((best, one) => (one.plan.scale < best.plan.scale - 0.005 ? one : best))
  const tall = view.screen ? view.height : Math.max(view.height, TALL)
  const tries = CHIPS.map((chip) => grow(at(chip, view.height), tall, 1))
  const full = pick(tries, 1)
  if (full.plan.scale <= 1 / SMALLEST) return full
  return pick(tries.map((one) => grow(one, Math.max(tall, TALLEST), 1 / SMALLEST)), 1 / SMALLEST)
}

/** A name on at most `most` lines (fits: is this text narrow enough?), broken between words - a word too long for a
 *  line inside it - and the last line cut with an ellipsis when more is left. */
export function wrapName(name: string, fits: (text: string) => boolean, most = 2): string[] {
  let rest = (name ?? '').trim().replace(/\s+/g, ' ')
  const lines: string[] = []
  const longest = (text: string, end = '') => {
    let n = text.length
    while (n > 1 && !fits(text.slice(0, n).trimEnd() + end)) n -= 1
    return n
  }
  while (rest) {
    const n = longest(rest)
    if (n >= rest.length) return [...lines, rest]
    if (lines.length === most - 1) return [...lines, `${rest.slice(0, longest(rest, '…')).trimEnd()}…`]
    const space = rest.lastIndexOf(' ', n)
    const end = space > 0 ? space : n
    lines.push(rest.slice(0, end).trimEnd())
    rest = rest.slice(end).trimStart()
  }
  return lines
}
