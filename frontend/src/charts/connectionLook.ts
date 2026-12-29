// 28-Dec: the look of the lines from the middle card of the Knowledge graph to the cards around it, the same in 3D
// (connectionLines3d.ts) and 2D (connectionLines2d.ts): thin, from light at the middle card to the card's own colour, a small dot
// where a line meets its card. The line of the card under the mouse (or pointed at, or selected) is stronger and a little
// thicker, the others lighter. When a view opens the lines grow once out of the middle card, then they stand still.
import { type Colours, shade } from './chartOption'

export const LINE_PX = 2 // px: a line's width in the first picture; it follows the zoom between LINE_LEAST and LINE_MOST
export const LINE_LEAST = 1.5
export const LINE_MOST = 5
export const STRONG = 1.7 // the marked line this much wider
export const FAINT = 0.3 // the others' strength while one is marked
export const DOT_PX = 8 // px: the dot at the card
export const GROW_MS = 350
export const TURN_MS = 120 // ms: from normal to stronger or lighter, and back

/** Fast at first, gently at the end. */
export const easeOut = (share: number) => 1 - (1 - Math.max(0, Math.min(1, share))) ** 3

/** A line's colours: at the middle card (light), at its card (on the dark theme a little brighter than the card's disc). */
export function lineColours(colour: string, colours: Colours): { from: string; to: string } {
  const to = colours.dark ? shade(colour, 0.25) : colour
  return { from: mix(colours.box, to, colours.dark ? 0.5 : 0.38), to }
}

const parts = (hex: string) => (/^#[0-9a-f]{6}$/i.test(hex) ? [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) : null)

/** `share` of b over a (#rrggbb both; else b). */
export function mix(a: string, b: string, share: number): string {
  const [x, y] = [parts(a), parts(b)]
  return x && y ? `#${x.map((v, i) => Math.round(v + (y[i] - v) * share).toString(16).padStart(2, '0')).join('')}` : b
}
