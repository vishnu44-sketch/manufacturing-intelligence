// 24-Dec (owner: "the user must click and move the mouse to the top, a little hard"): where a small HTML button stands
// beside a card of the 3D Knowledge graph (Graph3D `beside`). Pure px of the picture (y down), no React, no three.js.
// It stands right of the card's disc, at the disc's height (the label is under the disc, so neither is covered); near
// the picture's right edge, or when that place covers another card, left of it; then over the card, then under its
// label. A place must be whole inside the picture and clear of the card itself; of those, the first that covers no
// other card is taken, else (a crowded row) the one that covers the least. None fits (a very small picture): no button.
export interface Box {
  left: number
  right: number
  top: number
  bottom: number
}

export type BesideSide = 'right' | 'left' | 'above' | 'below'

export const BESIDE_GAP = 8 // px between the card and the button
export const BESIDE_EDGE = 6 // px kept free at the picture's edges
const UNDER_GAP = 4 // px between the middle card's name and its button
const covers = (a: Box, b: Box) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom
const within = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high)

/** 28-Dec: the button of the card in the middle: right under its name, as a part of the card (the lines to the groups run
 *  behind both); null when that is out of the picture or on another card. own: what the card draws. */
export function underPlace(disc: Box, own: Box[], size: { width: number; height: number }, area: Box, others: Box[] = []): { x: number; y: number; side: BesideSide } | null {
  if (area.right - area.left < size.width + 2 * BESIDE_EDGE) return null
  const left = within((disc.left + disc.right - size.width) / 2, area.left + BESIDE_EDGE, area.right - BESIDE_EDGE - size.width)
  const top = Math.max(disc.bottom, ...own.map((one) => one.bottom)) + UNDER_GAP
  const box: Box = { left, right: left + size.width, top, bottom: top + size.height }
  const inside = box.bottom <= area.bottom - BESIDE_EDGE
  return inside && !others.some((other) => covers(box, other)) ? { x: box.left, y: box.top, side: 'below' } : null
}

/** The button's top left corner and the side it stands on; null: no room for it.
 *  disc: the card's disc (with its ring), own: everything the card draws (its disc, its label), size: the button's,
 *  area: the picture, others: what the other cards (and the picture's own buttons) take. */
export function besidePlace(disc: Box, own: Box[], size: { width: number; height: number }, area: Box, others: Box[] = []): { x: number; y: number; side: BesideSide } | null {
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
  ]
  const boxOf = (at: { x: number; y: number }): Box => ({ left: at.x, right: at.x + size.width, top: at.y, bottom: at.y + size.height })
  const fits = tries.filter((at) => {
    const box = boxOf(at)
    return box.left >= room.left && box.right <= room.right && box.top >= room.top && box.bottom <= room.bottom
      && !all.some((mine) => covers(box, mine))
  })
  // the first that covers no other card; a crowded row: the one that covers the least of them
  const hides = (at: { x: number; y: number }) => {
    const box = boxOf(at)
    return others.reduce((sum, other) => (covers(box, other)
      ? sum + (Math.min(box.right, other.right) - Math.max(box.left, other.left)) * (Math.min(box.bottom, other.bottom) - Math.max(box.top, other.top)) : sum), 0)
  }
  let best: { at: (typeof fits)[number]; hidden: number } | null = null
  for (const at of fits) {
    const hidden = hides(at)
    if (!hidden) return at
    if (!best || hidden < best.hidden) best = { at, hidden }
  }
  return best?.at ?? null
}
