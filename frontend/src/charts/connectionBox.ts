// 28-Dec: the look of a card around the middle one of the Knowledge graph, the same in 3D (Graph3D) and 2D (graphOption): a
// clean box with a soft shadow, its icon on a light tint of its colour, its name on one line and a small line under it. A list
// (GraphNode.box.count) has its count big at the right and a chevron: it opens. A single record has neither; a name too long
// for its box ends in "…" (cut: the whole name on hover). On a phone the box is narrow: icon and count above the name.
// Pure: what to draw and where, in px from the place's top left corner.
import type { GraphNode } from '../types'
import { LOOK_COLOURS, lookOf } from '../components/graphData'
import { wrapName } from './acrossLayout'
import { type Colours, shade } from './chartOption'
import { mix } from './connectionLook'
import { factLine } from './graphLook'

export const BOX_EDGE = 2 // px: the box is this much inside its place (acrossLayout ends the lines there)
export const BOX_ROUND = 12
export const TILE_ROUND = 10
const NAME = 13.5
const NAME_LEAST = 11.5 // a list's name gets this small before a word is cut
const COUNT = 16
const SMALL = 12
const CHEVRON = { w: 5.5, h: 10 }
const PAD = 9
const TILE = 32
const RIGHT = 11 // px right of the chevron
const TEXT_X = BOX_EDGE + PAD + TILE + PAD
const AFTER_COUNT = 8 + CHEVRON.w + RIGHT + BOX_EDGE

export interface BoxText { text: string; x: number; y: number; size: number; weight: number; colour: string; right?: boolean } // y: its middle
export interface BoxDrawing {
  fill: string
  edge: string
  edgeWidth: number
  tile: { x: number; y: number; size: number; fill: string; icon: string }
  texts: BoxText[]
  chevron: { x: number; y: number; w: number; h: number; colour: string } | null
  cut: boolean
}
export type Measure = (text: string, size: number, bold: boolean) => number

/** What the box of this card says. */
export function boxWords(node: GraphNode): { name: string; small: string; count: string } {
  return { name: node.label, small: node.box?.small ?? factLine(node), count: node.box?.count ?? '' }
}

/** The width in which the names (and amounts) of all these lists stand on one line beside their counts. */
export function boxNeed(nodes: GraphNode[], measure: Measure): number {
  return Math.max(0, ...nodes.map(boxWords).map(({ name, small, count }) => (count
    ? Math.ceil(TEXT_X + Math.max(measure(name, NAME, true), measure(small, SMALL, false)) + 10 + measure(count, COUNT, true) + AFTER_COUNT) : 0)))
}

/** The box's own colours: on the dark theme a step lighter than the ground it stands on. */
const ground = (colours: Colours) => (colours.dark ? mix(colours.box, '#ffffff', 0.06) : colours.surface.replace(/^#(.)(.)(.)$/, '#$1$1$2$2$3$3'))

const light = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
/** How well two colours (#rrggbb) are told apart (WCAG: 1 to 21). */
export function contrast(a: string, b: string): number {
  const [x, y] = [light(a), light(b)]
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}
/** The colour, as much darker (dark theme: lighter) as it takes to be seen well on `on`. */
function clear(colour: string, on: string, dark: boolean): string {
  let made = colour
  for (let step = 0.1; step < 0.9 && contrast(made, on) < 3.2; step += 0.1) made = shade(colour, dark ? step : -step)
  return made
}

export function drawBox(node: GraphNode, size: { w: number; h: number }, colours: Colours, chosen: boolean, measure: Measure): BoxDrawing {
  const { name, small, count } = boxWords(node)
  const colour = LOOK_COLOURS[lookOf(node)]
  const base = ground(colours)
  const fill = chosen ? mix(base, colour, colours.dark ? 0.11 : 0.06) : base
  const tint = mix(fill, colour, colours.dark ? 0.26 : 0.13)
  const icon = clear(colour, tint, colours.dark)
  const phone = size.w < 170
  const mid = size.h / 2
  const tileSize = phone ? 26 : TILE
  const tile = { x: BOX_EDGE + PAD - (phone ? 1 : 0), y: phone ? BOX_EDGE + 7 : mid - tileSize / 2, size: tileSize, fill: tint, icon }
  const row = phone ? tile.y + tileSize / 2 : mid // the count's line
  const chevron = count ? { x: size.w - BOX_EDGE - RIGHT - CHEVRON.w, y: row - CHEVRON.h / 2, ...CHEVRON, colour: colours.muted } : null
  const countAt = size.w - AFTER_COUNT
  const x = phone ? tile.x : TEXT_X
  const room = (count && !phone ? countAt - measure(count, COUNT, true) - 8 : size.w - BOX_EDGE - PAD) - x
  let at = phone ? NAME - 1 : NAME
  while (count && at > (phone ? 10.5 : NAME_LEAST) && measure(name, at, true) > room) at -= 0.5
  const fits = (px: number, bold: boolean) => (text: string) => measure(text, px, bold) <= room
  const shown = wrapName(name, fits(at, true), 1)[0] ?? ''
  const smallAt = phone ? SMALL - 1 : SMALL
  const under = wrapName(small, fits(smallAt, false), 1)[0] ?? ''
  const middle = phone ? tile.y + tileSize + (size.h - BOX_EDGE - tile.y - tileSize) / 2 - 1 : mid
  return {
    fill, edge: chosen ? clear(colour, fill, colours.dark) : colours.dark ? mix(colours.box, '#ffffff', 0.16) : mix(colours.line, colours.box, 0.15),
    edgeWidth: chosen ? 1.5 : 1, tile, chevron, cut: shown.endsWith('…') && shown !== name,
    texts: [
      { text: shown, x, y: under ? middle - 8.5 : middle, size: at, weight: 700, colour: colours.ink },
      ...(under ? [{ text: under, x, y: middle + 9, size: smallAt, weight: 500, colour: colours.muted }] : []),
      ...(count ? [{ text: count, x: countAt, y: row, size: COUNT, weight: 700, colour: colours.ink, right: true }] : []),
    ],
  }
}

/** The soft shadow under a box; over: under the mouse, or pointed at with the keyboard. */
export const boxShadow = (colours: Colours, over: boolean) => ({
  blur: over ? 10 : 6, down: over ? 4 : 1.5, lift: over ? 2 : 0,
  colour: colours.dark ? `rgba(0,0,0,${over ? 0.65 : 0.4})` : `rgba(23,32,51,${over ? 0.26 : 0.13})`,
})
