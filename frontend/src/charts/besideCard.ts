// 24-Dec (owner: "the user must click and move the mouse to the top, a little hard"): where a small HTML button stands
// beside a card of the 3D Knowledge graph (Graph3D `beside`). Pure px of the picture (y down), no React, no three.js.
// It stands right of the card's disc, at the disc's height (the label is under the disc, so neither is covered); near
// the picture's right edge, or when that place covers another card, left of it; then over the card, then under its
// label. A place must be whole inside the picture and clear of the card itself; of those, the first that covers no
// other card is taken, else (a crowded row) the one that covers the least. None fits (a very small picture): no button.
// 24-Dec (owner: the button stood on the lines from the item to its groups): the picture's `lines` (the connections'
// trunks) count too - a place that a line passes through is never the first choice. With lines given, a corner of the
// picture (left ones first) is tried after the four sides: the button then always has a place that covers nothing.
export interface Box {
  left: number
  right: number
  top: number
  bottom: number
}

// 28-Dec: a card of a tidy grid (edge) has other cards on all sides: the button then stands on that card's own lower edge
// (its name and icon stay free) rather than on another card.
export type BesideSide = 'right' | 'left' | 'above' | 'below' | 'corner' | 'edge'

export const BESIDE_GAP = 8 // px between the card and the button
export const BESIDE_EDGE = 6 // px kept free at the picture's edges
const EDGE_IN = 9 // px of the card's lower edge the button covers ('edge')

export interface Line {
  x1: number
  y1: number
  x2: number
  y2: number
}

const covers = (a: Box, b: Box) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
const LINE_ROOM = 5 // px kept free on each side of a line

/** Does this line pass through the box (with LINE_ROOM around it)? */
export function crosses(line: Line, box: Box): boolean {
  let [from, to] = [0, 1]
  const [dx, dy] = [line.x2 - line.x1, line.y2 - line.y1]
  const cut = (step: number, low: number, high: number) => { // (the part of the line between low and high, one axis)
    if (!step) return low <= 0 && high >= 0
    const [a, b] = [low / step, high / step]
    from = Math.max(from, Math.min(a, b))
    to = Math.min(to, Math.max(a, b))
    return from <= to
  }
  return cut(dx, box.left - LINE_ROOM - line.x1, box.right + LINE_ROOM - line.x1)
    && cut(dy, box.top - LINE_ROOM - line.y1, box.bottom + LINE_ROOM - line.y1)
}
const within = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high)

/** The button's top left corner and the side it stands on; null: no room for it.
 *  disc: the card's disc (with its ring), own: everything the card draws (its disc, its label), size: the button's,
 *  area: the picture, others: what the other cards (and the picture's own buttons) take, lines: the lines drawn from
 *  this card (the connections' trunks). */
export function besidePlace(disc: Box, own: Box[], size: { width: number; height: number }, area: Box, others: Box[] = [],
  lines: Line[] = [], edge = false): { x: number; y: number; side: BesideSide } | null {
  const room = { left: area.left + BESIDE_EDGE, right: area.right - BESIDE_EDGE, top: area.top + BESIDE_EDGE, bottom: area.bottom - BESIDE_EDGE }
  if (room.right - room.left < size.width || room.bottom - room.top < size.height) return null
  const all = own.length ? own : [disc]
  const whole = all.reduce((sum, box) => ({ left: Math.min(sum.left, box.left), right: Math.max(sum.right, box.right),
    top: Math.min(sum.top, box.top), bottom: Math.max(sum.bottom, box.bottom) }), disc)
  const middleX = (disc.left + disc.right) / 2
  const middleY = (disc.top + disc.bottom) / 2
  const y = within(middleY - size.height / 2, room.top, room.bottom - size.height) // beside: as near the disc's height as the picture allows
  const x = within(middleX - size.width / 2, room.left, room.right - size.width) // over / under: as near its middle
  const tries: { x: number; y: number; side: BesideSide }[] = [
    { x: disc.right + BESIDE_GAP, y, side: 'right' },
    { x: disc.left - BESIDE_GAP - size.width, y, side: 'left' },
    { x, y: whole.top - BESIDE_GAP - size.height, side: 'above' },
    { x, y: whole.bottom + BESIDE_GAP, side: 'below' },
    ...(lines.length ? [
      { x: room.left, y: room.top, side: 'corner' as const }, { x: room.left, y: room.bottom - size.height, side: 'corner' as const },
      { x: room.right - size.width, y: room.bottom - size.height, side: 'corner' as const },
    ] : []),
  ]
  const boxOf = (at: { x: number; y: number }): Box => ({ left: at.x, right: at.x + size.width, top: at.y, bottom: at.y + size.height })
  const fits = tries.filter((at) => {
    const box = boxOf(at)
    return box.left >= room.left && box.right <= room.right && box.top >= room.top && box.bottom <= room.bottom
      && !all.some((mine) => covers(box, mine))
  })
  // the first that covers no other card and no line; a crowded row: the one that covers the least of them (a line
  // counts as much as a whole card)
  const hides = (at: { x: number; y: number }) => {
    const box = boxOf(at)
    const lined = lines.filter((line) => crosses(line, box)).length * size.width * size.height * 4
    return lined + others.reduce((sum, other) => (covers(box, other)
      ? sum + (Math.min(box.right, other.right) - Math.max(box.left, other.left)) * (Math.min(box.bottom, other.bottom) - Math.max(box.top, other.top)) : sum), 0)
  }
  if (edge && fits.every(hides)) {
    const at = { x, y: disc.bottom - EDGE_IN, side: 'edge' as const }
    if (at.y + size.height <= room.bottom && at.y >= room.top) return at
  }
  let best: { at: (typeof fits)[number]; hidden: number } | null = null
  for (const at of fits) {
    const hidden = hides(at)
    if (!hidden) return at
    if (!best || hidden < best.hidden) best = { at, hidden }
  }
  return best?.at ?? null
}
