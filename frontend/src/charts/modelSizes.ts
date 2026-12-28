// 28-Dec (owner: "length, width and height in mm with lines, like the 2D drawing"): the sizes on the Cost Estimator's 3D
// model. Dimension lines for length (X), width (Y) and height (Z) round the model's box, drawn as an SVG over the canvas
// (as the axis sign and the part's arrow are), so the numbers keep their size and face the viewer in every turn.
//   sizeLabels        the three texts from the known L x W x H (the 2D drawing's numbers); null = show no sizes
//   roundAlong        the axis a part is round along, as the 2D drawing found it (costDims viewSizes): then "Ø 56 mm"
//   layoutSizes       where the lines, arrows and labels go for the camera as it stands (pure)
//   sizeOverlay       keeps an <svg> in step with a layout (its colours are classes: they follow the theme by themselves)
//   paintSizes        the same layout on a 2D canvas, for "Download image"
//   sizesRoom         the smaller picture the model has to fit so that its sizes fit beside it
//   sizesInWords      the sizes for a screen reader
//
// How a place is chosen: each axis has four box edges; only one on the outline of the box seen from here is used, and its
// line stands off it to the outside, so no line runs through the model. Below and to the right are preferred, then a place
// that is in the picture and off `keepOut`. An axis seen end-on (depth in the front view) is left out, and so is one whose
// line is out of the picture (zoomed in) or whose label would cover another label.
//
// Wiring (MeshViewer.tsx)
//   - The parent holds `const [sizesOn, setSizesOn] = useState(false)` and gives MeshViewer `sizes: SizeLabel[] | null`,
//     null when off. Make the labels once (useMemo), not at every render:
//       part:  sizeLabels(mesh.bbox.size, { known: sizeOf(geometry), round: roundAlong(viewSizes(views, size)) })
//       pump:  sizeLabels(layout.size, { known: sizeFrom(pump.size_mm), places: 0 })
//     Without `known` the model's own box is used: right only because /api/cost/mesh and the pump model are in mm (cad/
//     service.py converts every STEP file to mm). For a model in another unit pass boxInMm: false.
//   - Separate parts: the sizes are those of the pump put together. Give null while `apart` is true (from the click on,
//     until the parts are together again) and disable the button. The same for a pump of separate files (source 'files'):
//     its parts lie side by side, so the box is not a pump's size.
//   - JSX, after the canvas' box and before the part's name, with no children (this module fills it):
//       <svg ref={sizesBox} aria-hidden="true" data-model-sizes=""
//         className="pointer-events-none absolute inset-0 size-full overflow-hidden select-none" />
//   - In the three.js effect: `const overlay = sizeOverlay(sizesBox.current)`; in render(), after renderer.render (the
//     camera's matrices are fresh then):
//       sizesNow = labels ? layoutSizes({ labels, size, camera, width: w, height: h, keepOut }) : null; overlay.update(sizesNow)
//     `labels` comes from a ref; `size` is mesh.bbox.size or layout.size (both are drawn centred on 0, 0, 0). Call render()
//     when `sizes` or `keepOut` changes; a theme change needs nothing. Keep w and h from the last resize: reading
//     clientWidth at every drawing is slow. On close: overlay.dispose(). There is nothing of three.js to free.
//   - keepOut (optional, pixels): the view's name { left: 0, top: 0, right: 100, bottom: 34 }, the axis sign
//     { left: 0, top: h - 74, right: 74, bottom: h }, the parts button { left: w - 146, top: 0, right: w, bottom: 58 }.
//   - Room: while the sizes are on the model has to stand a little smaller. In distanceFrom():
//       const room = sizesRoom(FOV, w, h)
//       Math.max(<the distance as today>, boxDistance(size, from, room.fov, room.aspect))
//     and after a toggle call place(named), or in a free view move the camera along its line by new / old distance.
//   - snapshot(): toDataURL() has the canvas only. Draw it on a 2D canvas of canvas.width x canvas.height
//     (ctx.drawImage(canvas, 0, 0), in the same tick as render()), then
//       paintSizes(ctx, sizesNow, { line: colours.edge, paper: colours.paper }, renderer.getPixelRatio())
//     with colours = designColours(dark), then toDataURL() of that one.
//   - The button (toolbar, beside "Separate parts"): text "Show sizes" / "Hide sizes", icon RulerDimensionLine (lucide),
//     aria-pressed is not needed as the text changes. Tell a screen reader sizesInWords(labels) in the page's status line
//     when it is switched on ("Length 245 mm, width 120 mm, height 90 mm"), and "The sizes are hidden" when off.
import type { PerspectiveCamera } from 'three'
import type { CostView } from '../costTypes'
import { ARROW, FONT, type Size3, TAIL, type ViewDims, textWidth } from '../components/costDims'
import { num } from '../components/costShared'
import type { Rect } from './pumpScene'

export type SizeAxis = 0 | 1 | 2 // X length, Y width, Z height
export interface SizeLabel { axis: SizeAxis; text: string; round: boolean }

export interface Point { x: number; y: number }
/** One dimension in pixels: its line, the arrows between the ends or outside them, two extension lines (x1, y1, x2, y2)
 *  and its label (the middle and the size of its box). */
export interface SizeLine {
  axis: SizeAxis
  text: string
  from: Point
  to: Point
  outside: boolean
  extensions: [number[], number[]]
  label: { x: number; y: number; w: number; h: number }
}

export interface SizesInput {
  labels: SizeLabel[]
  /** The model's box as it is drawn, and its middle (0, 0, 0 unless given). */
  size: Size3
  centre?: Size3
  camera: Pick<PerspectiveCamera, 'matrixWorld' | 'matrixWorldInverse' | 'projectionMatrix'>
  width: number
  height: number
  keepOut?: Rect[]
}

const AXES: SizeAxis[] = [0, 1, 2]
const NAMES = ['length', 'width', 'height']
const AWAY = 18 // from the box to a dimension line
const START = 4 // free between the box and an extension line
const PAST = 5 // an extension line goes on past the dimension line
const END_ON = Math.cos((15 * Math.PI) / 180) // an axis within 15 degrees of the line of sight is seen end-on
const LABEL_H = FONT + 7
const LABEL_PAD = 6
const EDGE = 3 // kept free at the picture's edge
const LEAST = 24 // at least this much of a line is in the picture
const SLIDES = [0.5, 0.3, 0.7] // where on the line the label may stand

/** The three texts. null when a size is not known for certain: nothing in mm, or the known size is not this model's. */
export function sizeLabels(box: Size3, { known = null, boxInMm = true, places = 1, round = null }: {
  known?: Size3 | null
  boxInMm?: boolean
  /** Decimals, as the 2D drawing has them: 1 for a part, 0 for a whole pump. */
  places?: number
  round?: SizeAxis | null
} = {}): SizeLabel[] | null {
  if (!known && !boxInMm) return null
  if (known && boxInMm && AXES.some((k) => Math.abs(known[k] - box[k]) > Math.max(1, known[k] * 0.02))) return null
  const texts = (known ?? box).map((v) => num(v, places))
  if (texts.some((t) => t === '0' || t === '-')) return null
  const across = round == null ? [] : AXES.filter((k) => k !== round)
  const isRound = across.length === 2 && texts[across[0]] === texts[across[1]]
  return AXES.map((axis) => {
    const diameter = isRound && axis !== round
    return { axis, text: `${diameter ? 'Ø ' : ''}${texts[axis]} mm`, round: diameter }
  })
}

/** The axis a part is a full circle along, as its 2D drawing shows it; null when it does not say so. */
export function roundAlong(views: Partial<Record<CostView['key'], ViewDims>>): SizeAxis | null {
  const circle = (key: CostView['key']) => !!views[key]?.across.round && !views[key]?.up
  return circle('side') ? 0 : circle('front') ? 1 : circle('top') ? 2 : null
}

/** "Length 245 mm, width 120 mm, height 90 mm" / "Length 245 mm, diameter 56 mm". */
export function sizesInWords(labels: SizeLabel[]): string {
  const words: string[] = []
  for (const { axis, text, round } of labels) {
    const word = round ? `diameter ${text.replace('Ø ', '')}` : `${NAMES[axis]} ${text}`
    if (!words.includes(word)) words.push(word)
  }
  return words.join(', ').replace(/^./, (c) => c.toUpperCase())
}

/** The field of view and aspect of the inner picture that leaves room for the sizes on every side (`more`: pixels on
 *  every side besides, for the part numbers). */
export function sizesRoom(fov: number, width: number, height: number, more = 0): { fov: number; aspect: number } {
  const w = Math.max(width - 80 - 2 * more, width * 0.6)
  const h = Math.max(height - 32 - 2 * more, height * 0.6)
  const half = Math.atan(Math.tan((fov * Math.PI) / 360) * (h / height))
  return { fov: (half * 360) / Math.PI, aspect: w / h }
}

const overlaps = (x: number, y: number, w: number, h: number, r: Rect) =>
  x - w / 2 < r.right && x + w / 2 > r.left && y - h / 2 < r.bottom && y + h / 2 > r.top
const clash = (a: SizeLine['label'], b: SizeLine['label']) =>
  Math.abs(a.x - b.x) < (a.w + b.w) / 2 + 3 && Math.abs(a.y - b.y) < (a.h + b.h) / 2 + 3
const between = (v: number, low: number, high: number) => Math.max(low, Math.min(v, high))

// the eight corners on the screen, x and y in turn (one set for all: a layout is finished before the next one starts)
const corners = new Float64Array(16)

/** Puts the box's corners on the screen; false when one is not in front of the camera. Corner i: bit k set = the far end of axis k. */
function project({ size, centre, camera, width, height }: SizesInput): boolean {
  const v = camera.matrixWorldInverse.elements
  const p = camera.projectionMatrix.elements
  for (let i = 0; i < 8; i += 1) {
    const x = (centre?.[0] ?? 0) + (i & 1 ? 0.5 : -0.5) * size[0]
    const y = (centre?.[1] ?? 0) + (i & 2 ? 0.5 : -0.5) * size[1]
    const z = (centre?.[2] ?? 0) + (i & 4 ? 0.5 : -0.5) * size[2]
    const ex = v[0] * x + v[4] * y + v[8] * z + v[12]
    const ey = v[1] * x + v[5] * y + v[9] * z + v[13]
    const ez = v[2] * x + v[6] * y + v[10] * z + v[14]
    const w = p[3] * ex + p[7] * ey + p[11] * ez + p[15]
    if (!(w > 1e-6)) return false
    corners[i * 2] = (((p[0] * ex + p[4] * ey + p[8] * ez + p[12]) / w + 1) / 2) * width
    corners[i * 2 + 1] = ((1 - (p[1] * ex + p[5] * ey + p[9] * ez + p[13]) / w) / 2) * height
  }
  return true
}

/** How much an axis points along the line of sight: 0 = across the picture, 1 = end-on. */
function endOn({ centre, camera }: SizesInput, axis: SizeAxis): number {
  const m = camera.matrixWorld.elements
  const [x, y, z] = [m[12] - (centre?.[0] ?? 0), m[13] - (centre?.[1] ?? 0), m[14] - (centre?.[2] ?? 0)]
  return Math.abs(axis === 0 ? x : axis === 1 ? y : z) / (Math.hypot(x, y, z) || 1)
}

/** The side of the edge a-b (length long) the model is not on: 1 / -1 for the normal (-uy, ux); 0 = it is on both sides. */
function outerSide(a: number, b: number, ux: number, uy: number): number {
  let [low, high] = [0, 0]
  for (let i = 0; i < 8; i += 1) {
    if (i === a || i === b) continue
    const off = (corners[i * 2] - corners[a * 2]) * -uy + (corners[i * 2 + 1] - corners[a * 2 + 1]) * ux
    low = Math.min(low, off)
    high = Math.max(high, off)
  }
  if (high <= 0.5 && high <= -low) return 1
  return low >= -0.5 ? -1 : 0
}

/** The part of the line from (x, y) along (dx, dy) that is in the picture, as shares 0..1; null when none is. */
function visible(x: number, y: number, dx: number, dy: number, width: number, height: number): [number, number] | null {
  let [from, to] = [0, 1]
  for (const [at, by, end] of [[x, dx, width], [y, dy, height]]) {
    if (Math.abs(by) < 1e-9) {
      if (at < EDGE || at > end - EDGE) return null
      continue
    }
    const [a, b] = [(EDGE - at) / by, (end - EDGE - at) / by]
    from = Math.max(from, Math.min(a, b))
    to = Math.min(to, Math.max(a, b))
  }
  return to >= from ? [from, to] : null
}

/** The best place for one dimension; null when there is none. */
function placeLine(input: SizesInput, { axis, text }: SizeLabel, placed: SizeLine[]): SizeLine | null {
  const { width, height, keepOut } = input
  const w = textWidth(text) + 2 * LABEL_PAD
  let best: SizeLine | null = null
  let least = Infinity
  for (let a = 0; a < 8; a += 1) {
    if (a & (1 << axis)) continue
    const b = a | (1 << axis)
    const [ax, ay] = [corners[a * 2], corners[a * 2 + 1]]
    const [dx, dy] = [corners[b * 2] - ax, corners[b * 2 + 1] - ay]
    const long = Math.hypot(dx, dy)
    if (long < 1) continue
    const [ux, uy] = [dx / long, dy / long]
    const side = outerSide(a, b, ux, uy)
    if (!side) continue
    const [nx, ny] = [-uy * side, ux * side]
    const [x, y] = [ax + nx * AWAY, ay + ny * AWAY]
    const seen = visible(x, y, dx, dy, width, height)
    if (!seen || (seen[1] - seen[0]) * long < Math.min(long * 0.99, LEAST)) continue
    const along = (w * Math.abs(ux) + LABEL_H * Math.abs(uy)) / 2 // half of what the label covers of the line's direction
    const across = (w * Math.abs(nx) + LABEL_H * Math.abs(ny)) / 2
    const onLine = long >= 2 * along + 2 * ARROW + 8
    // on the line, moved out as far as it needs to stay off the model; beside a line that is too short for it
    const off = onLine ? Math.max(0, across + START - AWAY) : across + START
    for (const slide of SLIDES) {
      if (slide !== 0.5 && !onLine) break
      const t = seen[0] + (seen[1] - seen[0]) * slide
      const [wantX, wantY] = [x + dx * t + nx * off, y + dy * t + ny * off]
      const label = {
        x: between(wantX, w / 2 + EDGE, width - w / 2 - EDGE), y: between(wantY, LABEL_H / 2 + EDGE, height - LABEL_H / 2 - EDGE), w, h: LABEL_H,
      }
      if (label.x < w / 2 || placed.some((one) => clash(one.label, label))) continue
      const hidden = keepOut?.some((r) => overlaps(label.x, label.y, w, LABEL_H, r)) ? 200 : 0
      const cost = hidden + 4 * Math.hypot(label.x - wantX, label.y - wantY) + 60 * Math.abs(slide - 0.5)
        + 60 * (1 - (seen[1] - seen[0])) - 40 * (ny + 0.5 * nx)
      if (cost >= least) continue
      least = cost
      const extension = (ex: number, ey: number) => [ex + nx * START, ey + ny * START, ex + nx * (AWAY + PAST), ey + ny * (AWAY + PAST)]
      best = {
        axis, text, from: { x, y }, to: { x: x + dx, y: y + dy }, outside: long < 3 * ARROW + 2,
        extensions: [extension(ax, ay), extension(ax + dx, ay + dy)], label,
      }
    }
  }
  return best
}

/** The dimensions to draw for the camera as it stands (none to three). */
export function layoutSizes(input: SizesInput): SizeLine[] {
  const placed: SizeLine[] = []
  if (!(input.width > 0) || !(input.height > 0) || !project(input)) return placed
  // a diameter is given once, on the axis that is seen better
  const rounds = input.labels.filter((l) => l.round).sort((a, b) => {
    const by = endOn(input, a.axis) - endOn(input, b.axis)
    return Math.abs(by) < 0.01 ? a.axis - b.axis : by
  })
  let roundDone = false
  for (const label of [...input.labels.filter((l) => !l.round), ...rounds]) {
    if ((label.round && roundDone) || endOn(input, label.axis) > END_ON) continue
    const line = placeLine(input, label, placed)
    if (!line) continue
    placed.push(line)
    roundDone ||= label.round
  }
  return placed
}

/** A dimension's strokes (each x1, y1, x2, y2) and its two arrowheads (each three corners). */
export function sizeShapes({ from, to, outside, extensions }: SizeLine): { strokes: number[][]; heads: number[][] } {
  const long = Math.hypot(to.x - from.x, to.y - from.y) || 1
  const [ux, uy] = [(to.x - from.x) / long, (to.y - from.y) / long]
  const head = (at: Point, way: number) => { // way: where the arrow's body lies from its tip, along the line
    const [bx, by] = [at.x + ux * ARROW * way, at.y + uy * ARROW * way]
    const half = ARROW * 0.4
    return [at.x, at.y, bx - uy * half, by + ux * half, bx + uy * half, by - ux * half]
  }
  const tail = outside ? TAIL : 0
  return {
    strokes: [...extensions, [from.x - ux * tail, from.y - uy * tail, to.x + ux * tail, to.y + uy * tail]],
    heads: outside ? [head(from, -1), head(to, 1)] : [head(from, 1), head(to, -1)],
  }
}

const SVG = 'http://www.w3.org/2000/svg'

/** Fills an empty <svg> laid over the canvas and keeps it in step: update() at every drawing, null = nothing shown. */
export function sizeOverlay(svg: SVGSVGElement | null) {
  const add = (parent: Element, tag: string, attributes: Record<string, string>) => {
    const node = document.createElementNS(SVG, tag)
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value)
    return parent.appendChild(node)
  }
  const root = svg && add(svg, 'g', {})
  // all the lines first, so that no line runs over a label
  const lines = root ? AXES.map(() => {
    const group = add(root, 'g', { visibility: 'hidden' })
    return {
      group,
      halo: add(group, 'path', { class: 'stroke-card', 'stroke-width': '3.5', 'stroke-opacity': '0.8', fill: 'none' }),
      line: add(group, 'path', { class: 'stroke-heading', 'stroke-width': '1.25', fill: 'none' }),
      heads: add(group, 'path', { class: 'fill-heading' }),
    }
  }) : []
  const labels = root ? AXES.map(() => {
    const group = add(root, 'g', { visibility: 'hidden' })
    return {
      group,
      box: add(group, 'rect', { class: 'fill-card stroke-border', rx: '4' }),
      text: add(group, 'text', {
        class: 'fill-heading font-semibold tabular-nums', 'font-size': String(FONT), 'text-anchor': 'middle', 'dominant-baseline': 'central',
      }),
    }
  }) : []
  const set = (node: Element, name: string, value: number) => node.setAttribute(name, value.toFixed(1))
  const path = (shapes: number[][], close: string) => shapes.map((s) => {
    let d = ''
    for (let i = 0; i < s.length; i += 2) d += `${i ? 'L' : 'M'}${s[i].toFixed(1)} ${s[i + 1].toFixed(1)}`
    return d + close
  }).join('')

  return {
    update(layout: SizeLine[] | null): void {
      lines.forEach((slot, i) => {
        const one = layout?.[i]
        const text = labels[i]
        for (const { group } of [slot, text]) group.setAttribute('visibility', one ? 'visible' : 'hidden')
        if (!one) return
        const { strokes, heads } = sizeShapes(one)
        const d = path(strokes, '')
        slot.halo.setAttribute('d', d)
        slot.line.setAttribute('d', d)
        slot.heads.setAttribute('d', path(heads, 'Z'))
        slot.group.setAttribute('data-size-axis', 'xyz'[one.axis])
        const { x, y, w, h } = one.label
        set(text.box, 'x', x - w / 2)
        set(text.box, 'y', y - h / 2)
        set(text.box, 'width', w)
        set(text.box, 'height', h)
        set(text.text, 'x', x)
        set(text.text, 'y', y)
        if (text.text.textContent !== one.text) text.text.textContent = one.text
      })
    },
    dispose(): void { root?.remove() },
  }
}

/** Paints a layout on a 2D canvas that already holds the model's picture. ratio = the canvas' pixels per CSS pixel. */
export function paintSizes(ctx: CanvasRenderingContext2D, layout: SizeLine[] | null, colours: { line: string; paper: string }, ratio = 1,
  font = "'Poppins', 'Segoe UI', sans-serif"): void {
  if (!layout?.length) return
  ctx.save()
  ctx.scale(ratio, ratio)
  const trace = (points: number[]) => {
    for (let i = 0; i < points.length; i += 2) {
      if (i) ctx.lineTo(points[i], points[i + 1])
      else ctx.moveTo(points[i], points[i + 1])
    }
  }
  ctx.fillStyle = colours.line
  for (const one of layout) {
    const { strokes, heads } = sizeShapes(one)
    ctx.beginPath()
    strokes.forEach(trace)
    ctx.strokeStyle = colours.paper
    ctx.lineWidth = 3.5
    ctx.stroke()
    ctx.strokeStyle = colours.line
    ctx.lineWidth = 1.25
    ctx.stroke()
    ctx.beginPath()
    for (const head of heads) { trace(head); ctx.closePath() }
    ctx.fill()
  }
  ctx.font = `600 ${FONT}px ${font}`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (const { text, label: { x, y, w, h } } of layout) {
    ctx.fillStyle = colours.paper
    ctx.fillRect(x - w / 2, y - h / 2, w, h)
    ctx.fillStyle = colours.line
    ctx.fillText(text, x, y)
  }
  ctx.restore()
}
