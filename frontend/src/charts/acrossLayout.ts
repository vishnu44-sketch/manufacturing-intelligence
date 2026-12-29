// Where the cards of the Knowledge graph's one picture stand, in 2D (graphOption) and 3D (Graph3D), and the lines to them: pure
// px, y up, the card in the middle at 0, 0. 28-Dec (owner: "too many, not able to see"): one card for each group, all of one
// size, in a column on each side of the middle card (left, right, left ...: the sides differ by one card at most), both centred
// on it, and it in the centre of the drawing; the drawing is only as tall as they need. 28-Dec (owner: "that line is not
// good"): the lines are those of a mind map - out of the left and the right of the middle card's circle, level past its name
// (so its name and buttons stay free), then one soft S-bend into the middle of the card's side. The lines of a side bend at
// the same place and end in the order they start in, so they never cross. On a phone the cards stand in two columns under the
// middle card: the lines leave the circle's sides, go down behind its name and between the columns. Everything has a size in
// the graph's own units: when it is too big for the drawing all of it shrinks together, so what does not overlap here never
// overlaps on the screen.
import { NARROW } from './chartOption'

/** The cards around one card: the card in the middle (its id) and those around it, in their order. */
export interface Across3D {
  anchor: string
  ids: string[]
}

/** What one node takes, in px around its middle (y up): side = half its width, up / down = above / under its middle. ring: the
 *  radius of the middle card's circle, its name under it (none: the card is a box, as in 2D). */
export interface Room {
  side: number
  up: number
  down: number
  ring?: number
}

export const FIT_PAD = 24 // px kept free around the nodes and their cards, in the first picture and after Fit
const PHONE_PAD = 8
const ZOOM_ROOM = 44 // px kept free at both sides: the zoom buttons stand at the right (a phone: over the middle card's row)
const LEAST_TALL = 340 // px: the lowest drawing (the middle card, its name and its buttons)
const TRUNK = 60 // px between the middle card and the cards beside it: the lines bend there; up to TRUNK_WIDE with room
const TRUNK_WIDE = 120
const NAME_ROOM = 4 // px a line keeps from the middle card's name
const EDGE_IN = 2 // px: the box of a card is this much inside its place (connectionBox.BOX_EDGE)
const START_GAP = 8 // px between two lines where they leave the circle (less for many: START_SPAN of its radius each way)
const START_SPAN = 0.42
const CORNER = 14 // px: a phone's round corners
const STEPS = 96 // a line is this many short pieces
const ROW_GAP = 16 // px between two cards, one above the other
const UNDER = 42 // px under the middle card's name on a phone: its button stands there
const GUTTER = 36 // px between the two columns under the middle card (a phone)
/** The cards' sizes, the one with the longest names first (wider when a list's name and count need it: acrossPlan's need). */
export const CHIPS = [{ w: 240, h: 62 }, { w: 208, h: 62 }]
export const CHIP_PHONE = { w: 150, h: 78 }
/** With room to spare the camera comes this much nearer at most: the cards up to 1 / ZOOM_IN times as big. */
export const ZOOM_IN = 0.8

export interface Point { x: number; y: number }

/** The picture: the cards' size, their middles (spots) and their lines (from the middle card to the card's near side), the box
 *  around all of it, how tall the drawing must be, and how much too big it is for the drawing (scale <= 1: it fits). */
export interface AcrossPlan {
  chip: { w: number; h: number }
  spots: Map<string, Point>
  lines: Map<string, Point[]>
  box: { left: number; right: number; top: number; bottom: number }
  height: number
  scale: number
}

type Cubic = [Point, Point, Point, Point]

/** A smooth line of STEPS equal pieces along these curves (and straight parts: two points), one after the other. */
function trace(parts: (Cubic | [Point, Point])[]): Point[] {
  const fine: Point[] = []
  for (const part of parts) {
    const [a, b, c, d] = part.length === 4 ? part : [part[0], part[0], part[1], part[1]]
    for (let i = fine.length ? 1 : 0; i <= 48; i += 1) {
      const t = i / 48
      const [p, q, r, s] = [(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3]
      fine.push({ x: p * a.x + q * b.x + r * c.x + s * d.x, y: p * a.y + q * b.y + r * c.y + s * d.y })
    }
  }
  const far = [0]
  for (let i = 1; i < fine.length; i += 1) far.push(far[i - 1] + Math.hypot(fine[i].x - fine[i - 1].x, fine[i].y - fine[i - 1].y))
  let k = 0
  return Array.from({ length: STEPS + 1 }, (_, i) => {
    const want = (far[far.length - 1] * i) / STEPS
    while (k < far.length - 2 && far[k + 1] < want) k += 1
    const share = Math.min(1, (want - far[k]) / (far[k + 1] - far[k] || 1))
    return { x: fine[k].x + (fine[k + 1].x - fine[k].x) * share, y: fine[k].y + (fine[k + 1].y - fine[k].y) * share }
  })
}

const at = (x: number, y: number): Point => ({ x, y })
/** A round corner from a to b, its corner at c. */
const corner = (a: Point, c: Point, b: Point): Cubic => [a, at(a.x + (c.x - a.x) * 0.55, a.y + (c.y - a.y) * 0.55), at(b.x + (c.x - b.x) * 0.55, b.y + (c.y - b.y) * 0.55), b]
/** An S from a to b, level (or, down: upright) at both ends. */
const bend = (a: Point, b: Point, down = false): Cubic => (down
  ? [a, at(a.x, (a.y + b.y) / 2), at(b.x, (a.y + b.y) / 2), b] : [a, at((a.x + b.x) / 2, a.y), at((a.x + b.x) / 2, b.y), b])

/** Where line i of n leaves the middle card: evenly spread around its middle, the first one on top. */
function startOf(middle: Room, i: number, n: number): Point {
  const most = (middle.ring ?? middle.up) * START_SPAN
  const y = ((n - 1) / 2 - i) * Math.min(START_GAP, (2 * most) / Math.max(1, n - 1))
  return at(middle.ring ? Math.sqrt(middle.ring ** 2 - y ** 2) : middle.side, y)
}

/** Where the lines of a side bend (x > 0): as near the circle as the lowest one can without touching the name under it. */
function bendAt(middle: Room, n: number, end: Point): number {
  const start = startOf(middle, n - 1, n)
  if (!middle.ring) return middle.side
  const past = middle.side + NAME_ROOM
  for (let x = middle.ring + NAME_ROOM; x < past; x += 2) {
    const line = trace([bend(at(x, start.y), end)])
    if (!line.some((p) => p.x < past && p.y < NAME_ROOM - middle.ring!)) return x
  }
  return past
}

/** The line to a card beside the middle one (side -1: left), to `end` (as on the right side: x > 0); lowest: that of the side. */
function sideLine(middle: Room, i: number, n: number, end: Point, lowest: Point, side: number): Point[] {
  const start = startOf(middle, i, n)
  const turn = at(bendAt(middle, n, lowest), start.y)
  return trace([...(turn.x > start.x ? [[start, turn] as [Point, Point]] : []), bend(turn, end)]).map(({ x, y }) => at(side * x, y))
}

/** A phone: the line to the card in row i of n under the middle card: out of the circle's side, down behind its name, along its
 *  own lane between the columns (the first row's the outermost), round into the card. (No circle: straight down.) */
function lowLine(middle: Room, i: number, n: number, end: Point, side: number): Point[] {
  const lane = n > 1 ? 3 + (end.x - 6) * (1 - i / (n - 1)) : end.x / 2
  const turn = Math.min(CORNER, end.x - lane)
  const parts: (Cubic | [Point, Point])[] = []
  let from = at(lane, -middle.down)
  if (middle.ring) {
    const start = startOf(middle, i, n)
    const out = middle.ring + 9 + (n - 1 - i) * 2
    const down = at(out, start.y - (out - start.x))
    parts.push(corner(start, at(out, start.y), down))
    const top = at(out, -middle.ring - 6)
    if (top.y < down.y) parts.push([down, top])
    parts.push(bend(parts[parts.length - 1][parts[parts.length - 1].length - 1] as Point, from, true))
  }
  const low = at(lane, end.y + turn)
  parts.push([from, low], corner(low, at(lane, end.y), at(lane + turn, end.y)))
  from = at(lane + turn, end.y)
  if (from.x < end.x) parts.push([from, end])
  return trace(parts).map(({ x, y }) => at(side * x, y))
}

/** screen: full screen - the drawing is as tall as the view; else only as tall as the cards need. need: the width the cards' words
 *  take on one line. */
export function acrossPlan(ids: string[], middle: Room, view: { width: number; height: number; screen?: boolean; need?: number }): AcrossPlan {
  const phone = view.width < NARROW
  const pad = phone ? PHONE_PAD : FIT_PAD
  const room = Math.max(1, view.width - 2 * (phone ? PHONE_PAD : ZOOM_ROOM))
  const laid = (chip: { w: number; h: number }): AcrossPlan => {
    const spots = new Map<string, Point>()
    const lines = new Map<string, Point[]>()
    const box = { left: -middle.side, right: middle.side, top: middle.up, bottom: -middle.down }
    const pitch = chip.h + ROW_GAP
    const put = (id: string, x: number, y: number, line: Point[]) => {
      spots.set(id, { x, y })
      lines.set(id, line)
      box.left = Math.min(box.left, x - chip.w / 2)
      box.right = Math.max(box.right, x + chip.w / 2)
      box.top = Math.max(box.top, y + chip.h / 2)
      box.bottom = Math.min(box.bottom, y - chip.h / 2)
    }
    if (phone) {
      const top = -middle.down - UNDER - chip.h / 2
      if (ids.length === 1) put(ids[0], 0, top, trace([[at(0, -(middle.ring ?? middle.down)), at(0, top + chip.h / 2)]]))
      else ids.forEach((id, i) => {
        const side = i % 2 ? 1 : -1
        const y = top - Math.floor(i / 2) * pitch
        put(id, (side * (GUTTER + chip.w)) / 2, y, lowLine(middle, Math.floor(i / 2), Math.ceil((ids.length - (i % 2)) / 2), at(GUTTER / 2 + EDGE_IN, y), side))
      })
      box.left = Math.min(box.left, -box.right) // (the middle card in the centre)
      box.right = -box.left
    } else {
      const columns: [string[], string[]] = [ids.filter((_, i) => i % 2 === 0), ids.filter((_, i) => i % 2 === 1)]
      if (ids.length === 1) columns.reverse() // (one card: at the right)
      const inner = middle.side + Math.max(TRUNK, Math.min(TRUNK_WIDE, room / 2 - middle.side - chip.w))
      columns.forEach((column, c) => {
        const side = c ? 1 : -1
        column.forEach((id, i) => {
          const y = ((column.length - 1) / 2 - i) * pitch
          put(id, side * (inner + chip.w / 2), y, sideLine(middle, i, column.length, at(inner + EDGE_IN, y), at(inner + EDGE_IN, (-(column.length - 1) / 2) * pitch), side))
        })
      })
      // the middle card in the centre of the drawing, both ways
      box.right = Math.max(inner + chip.w, box.right)
      box.left = -box.right
      box.top = Math.max(box.top, -box.bottom)
      box.bottom = -box.top
    }
    const [wide, tall] = [(box.right - box.left) / room, box.top - box.bottom]
    // as tall as the cards are drawn: a little nearer when there is room for it at the sides
    const height = view.screen ? view.height : Math.ceil(Math.max(phone ? 0 : LEAST_TALL,
      Math.min(tall / Math.max(ZOOM_IN, wide) + 2 * pad, Math.max(view.height, tall + 2 * pad))))
    return { chip, spots, lines, box, height, scale: Math.max(wide, tall / Math.max(1, height - 2 * pad)) }
  }
  if (phone) return laid(CHIP_PHONE)
  const tries = CHIPS.map(({ w, h }) => laid({ w: Math.max(w, view.need ?? 0), h }))
  return tries.find((one) => one.scale <= 1) ?? tries.reduce((best, one) => (one.scale < best.scale - 0.005 ? one : best))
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
