// 24-Dec: the overall sizes on the Cost Estimator's 2D drawings, worked out from what is already there (pure functions;
// CostDimView.tsx draws them). Nothing is read again: the reader (cad/service.py, CadQuery's SVG export) writes every
// line of a view in mm - only the group's scale / translate turns them into px - so a stored drawing holds its own size.
//   readView     the drawn box in mm and where it lies in the image (without the image's margins)
//   viewSizes    the two sizes of a view: the page's L x W x H on the view's axes (front: X right, Z up; top: X right,
//                Y up; side: Y right, Z up), only when the drawn box agrees with them - else null (no sizes shown)
//   isCircle     true only when a full circle as large as the drawn box is really drawn and nothing lies outside it
//                (seen along one axis as a circle, the part's cross size in the other two views is that diameter)
//   layoutDims   where the picture, the lines, the arrows and the numbers go in a box of so many px
import type { CostGeometry, CostView } from '../costTypes'
import { num } from './costShared'

export type Size3 = [number, number, number] // L (X), W (Y), H (Z) in mm

export interface ReadView {
  image: { width: number; height: number } // the SVG's own px
  scale: number // px of the SVG per mm
  left: number // the drawn box's corner in the SVG's px
  top: number
  w: number // the drawn box in mm
  h: number
  minX: number
  minY: number
  lines: number[][] // each path's points: x, y, x, y ... in mm
}

export interface Dim { text: string; mm: number; round: boolean }
export interface ViewDims { read: ReadView; across: Dim; up: Dim | null } // up null: a circle, across is its diameter

const AXES: Record<CostView['key'], [number, number, number] | null> = { // [right, up, the axis looked along]
  front: [0, 2, 1], top: [0, 1, 2], side: [1, 2, 0], iso: null,
}
const CIRCLE_TOL = 0.02 // mm: the drawn coordinates are rounded to 0.01
const CIRCLE_GAP = (1 * Math.PI) / 180 // the widest opening in a circle that still counts as closed

/** The size of a part, or null when one of the three is not known. */
export function sizeOf(geometry: Pick<CostGeometry, 'length_mm' | 'width_mm' | 'height_mm'> | null | undefined): Size3 | null {
  return geometry ? sizeFrom([geometry.length_mm, geometry.width_mm, geometry.height_mm]) : null
}

export function sizeFrom(size: (number | null | undefined)[] | null | undefined): Size3 | null {
  return size?.length === 3 && size.every((v) => typeof v === 'number' && Number.isFinite(v) && v > 0) ? (size as Size3) : null
}

/** What a view's SVG holds; null when it is not as the reader writes it (then nothing is known for certain). */
export function readView(svg: string): ReadView | null {
  const head = /<svg[^>]*?\swidth="([\d.]+)"\s+height="([\d.]+)"/.exec(svg)
  const move = /<g transform="scale\(([^,\s]+),\s*-([^)\s]+)\)\s*translate\(([^,\s]+),\s*([^)\s]+)\)"/.exec(svg)
  if (!head || !move) return null
  const [width, height] = [Number(head[1]), Number(head[2])]
  const [scale, scaleY, shiftX, shiftY] = move.slice(1).map(Number)
  if (![width, height, scale, shiftX, shiftY].every(Number.isFinite) || scale <= 0 || scale !== scaleY) return null
  let [minX, maxX, minY, maxY] = [Infinity, -Infinity, Infinity, -Infinity]
  const lines: number[][] = []
  for (const path of svg.matchAll(/<path d="([^"]*)"/g)) {
    if (/[^\d\s.,eE+\-ML]/.test(path[1])) return null // a curve command: its box can't be read from its points
    const points = path[1].split(/[ML,\s]+/).filter(Boolean).map(Number)
    if (points.length % 2 || !points.every(Number.isFinite)) return null
    for (let i = 0; i < points.length; i += 2) {
      minX = Math.min(minX, points[i])
      maxX = Math.max(maxX, points[i])
      minY = Math.min(minY, points[i + 1])
      maxY = Math.max(maxY, points[i + 1])
    }
    if (points.length) lines.push(points)
  }
  if (!(maxX > minX) || !(maxY > minY)) return null
  return {
    image: { width, height }, scale, left: (minX + shiftX) * scale, top: -(maxY + shiftY) * scale,
    w: maxX - minX, h: maxY - minY, minX, minY, lines,
  }
}

/** True when the drawn outline is a circle: a closed circle as wide and high as the drawing, nothing outside it. */
export function isCircle(read: ReadView): boolean {
  if (Math.abs(read.w - read.h) > 2 * CIRCLE_TOL) return false
  const radius = (read.w + read.h) / 4
  if (radius < 50 * CIRCLE_TOL) return false // too small to tell a circle from a polygon
  const [cx, cy] = [read.minX + read.w / 2, read.minY + read.h / 2]
  const off = (x: number, y: number) => Math.hypot(x - cx, y - cy) - radius
  const arcs: [number, number][] = []
  for (const line of read.lines) {
    for (let i = 0; i < line.length; i += 2) {
      const [x, y] = [line[i], line[i + 1]]
      const here = off(x, y)
      if (here > CIRCLE_TOL) return false // a corner outside the circle
      if (i === 0 || here < -CIRCLE_TOL) continue
      const [px, py] = [line[i - 2], line[i - 1]]
      // the middle of the stroke too: a polygon has only its corners on the circle
      if (Math.abs(off(px, py)) > CIRCLE_TOL || Math.abs(off((x + px) / 2, (y + py) / 2)) > CIRCLE_TOL) continue
      const from = Math.atan2(py - cy, px - cx)
      let turn = Math.atan2(y - cy, x - cx) - from
      if (turn > Math.PI) turn -= 2 * Math.PI
      if (turn < -Math.PI) turn += 2 * Math.PI
      const start = turn < 0 ? from + turn : from
      const low = start < -Math.PI ? start + 2 * Math.PI : start
      arcs.push([low, low + Math.abs(turn)])
    }
  }
  if (!arcs.length) return false
  arcs.sort((a, b) => a[0] - b[0])
  let reached = arcs[0][0]
  for (const [from, to] of arcs) {
    if (from - reached > CIRCLE_GAP) return false
    reached = Math.max(reached, to)
  }
  return arcs[0][0] + 2 * Math.PI - reached <= CIRCLE_GAP
}

const agrees = (drawn: number, known: number) => Math.abs(drawn - known) <= Math.max(0.1, known * 0.002)

/** The sizes of every view by its key; a view whose sizes are not certain is left out. whole = a whole pump: plain
 *  length, width and height only, never a diameter. places = decimals, as the page shows the same size. */
export function viewSizes(views: CostView[], size: Size3 | null, { whole = false, places = 1 } = {}): Partial<Record<CostView['key'], ViewDims>> {
  const out: Partial<Record<CostView['key'], ViewDims>> = {}
  if (!size) return out
  const texts = size.map((v) => num(v, places))
  const known = views.flatMap((view) => {
    const axes = AXES[view.key]
    const read = axes && readView(view.svg)
    return axes && read && agrees(read.w, size[axes[0]]) && agrees(read.h, size[axes[1]])
      && texts[axes[0]] !== '0' && texts[axes[1]] !== '0' ? [{ key: view.key, axes, read }] : []
  })
  const round = whole ? undefined : known.find(({ axes, read }) => texts[axes[0]] === texts[axes[1]] && isCircle(read))
  // seen along this axis the part is a circle: its size on the other two axes is that circle's diameter
  const along = round?.axes[2]
  for (const { key, axes, read } of known) {
    const dim = (axis: number): Dim => {
      const isRound = along !== undefined && axis !== along
      return { text: isRound ? `Ø ${texts[axis]}` : texts[axis], mm: size[axis], round: isRound }
    }
    out[key] = { read, across: dim(axes[0]), up: axes[2] === along ? null : dim(axes[1]) }
  }
  return out
}

/** "200 by 56 mm", "200 by 56 mm diameter", "56 mm diameter" - for a screen reader. */
export function dimsInWords({ across, up }: ViewDims): string {
  const plain = (dim: Dim) => dim.text.replace('Ø ', '')
  if (!up) return `${plain(across)} mm diameter`
  if (across.round && !up.round) return `${plain(across)} mm diameter by ${plain(up)} mm`
  return `${plain(across)} by ${plain(up)} mm${up.round ? ' diameter' : ''}`
}

// ---------- the places, in px ----------

export const FONT = 12
export const ARROW = 6
const AWAY = 12 // from the drawing to a dimension line
export const TAIL = 14 // an arrow outside its extension lines, with its tail
const SIDE = 8 // from an upright dimension line to its number
const EDGE = 3 // kept free at the box's edge
const BELOW = AWAY + FONT + 5
const INSIDE = 3 * ARROW + 2 // a size at least this long has its arrows inside

export const textWidth = (text: string) => text.length * 7.2

export interface DimLayout {
  height: number
  part: { x: number; y: number; w: number; h: number } // the drawn part
  image: { x: number; y: number; w: number; h: number } // the SVG's own image, with its margins
  across: { y: number; outside: boolean; textX: number; textY: number }
  up: { x: number; outside: boolean; textX: number; textY: number } | null
}

/** The picture as large as the box allows with its sizes beside it, all in the middle of the box. */
export function layoutDims({ read, across, up }: ViewDims, width: number, maxHeight: number, shrink = false): DimLayout {
  const wide = textWidth(across.text)
  const right = up ? AWAY + SIDE + textWidth(up.text) + EDGE : EDGE
  const top = up ? TAIL + EDGE : EDGE // an outside arrow of a flat part stands above it
  const room = width - EDGE - right
  // a number wider than the part stands out left of it, and needs that room too
  const fitX = Math.max(10, room >= wide ? room : 2 * room - wide) / read.w
  const fitY = (maxHeight - top - BELOW) / read.h
  let k = Math.min(fitX, fitY)
  // a part that is not flat has its arrows inside: it may use that room
  if (up && read.h * k >= INSIDE) k = Math.min(fitX, (maxHeight - EDGE - BELOW) / read.h)
  const [w, h] = [read.w * k, read.h * k]
  const upOutside = h < INSIDE
  const above = up && upOutside ? top : EDGE
  const height = shrink ? Math.min(maxHeight, above + h + BELOW) : maxHeight
  const acrossOutside = w < INSIDE
  const over = Math.max(0, wide / 2 - w / 2, acrossOutside ? TAIL : 0) // what stands out left of a narrow part
  const x = Math.max((width - w - right + EDGE) / 2, over + EDGE)
  const y = above + (height - above - h - BELOW) / 2
  const zoom = k / read.scale
  return {
    height,
    part: { x, y, w, h },
    image: { x: x - read.left * zoom, y: y - read.top * zoom, w: read.image.width * zoom, h: read.image.height * zoom },
    across: { y: y + h + AWAY, outside: acrossOutside, textX: x + w / 2, textY: y + h + AWAY + FONT + 1 },
    up: up && { x: x + w + AWAY, outside: upOutside, textX: x + w + AWAY + SIDE, textY: y + h / 2 + FONT * 0.35 },
  }
}
