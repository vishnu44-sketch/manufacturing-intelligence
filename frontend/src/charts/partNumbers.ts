// 28-Dec: numbers on the parts of the whole pump in MeshViewer.tsx, like the balloons of an assembly drawing: one small
// circle with the part's number (its `seq`, as in the parts list) for every different part, outside the pump, with a thin
// line to the part. A click on a circle picks the part.
//
// How it works
//   - Anchors (`findAnchors`): the point a line ends at. The pump is drawn once, coarsely, into a small grid in memory
//     (GRID cells on the long side, no WebGL); every cell knows the piece in front. A part's anchor is a point well
//     inside the visible area of its best visible piece; a part no cell shows is hidden inside: the nearest corner of its
//     nearest piece, with a lighter dashed line. An anchor stays where it is while it can still be seen. This runs only
//     when the view has been still for SETTLE_MS; in between the anchors just travel with their parts.
//   - Places (`placeNumbers`, on every drawing, only simple sums): the circles sit on a rounded frame round the pump, kept
//     inside the picture and off the `keepOut` corners. Every circle goes to the side of the frame nearest to its part and
//     keeps that side until another is clearly nearer; then they are pushed apart, and lines that cross change places.
//   - Many parts: the circles shrink (SIZES), past MANY parts the lines get thinner, and only when even the smallest
//     circles have no room some are left out: the picked one never, the hidden and the least visible parts first. A part
//     that lies outside the picture (zoomed in) has no circle.
//   - A pump cut open (`cut`): only what is left of it counts. A part seen through the cut gets a full line, one that is
//     still hidden a dashed one, and a part cut away completely has no circle (a line would end at nothing).
// 28-Dec (owner: "in 3D can we add the price also"): with `prices` the label is a pill, number and price in one:
// "8 · INR 32,500", what the part costs in one pump; "8 · not costed" without a cost; a price the person only tries has a
// dashed border in the warning colour and the word "trial".
//   - Places (`placeLabels`): all pills are as wide as the widest, so any two can change places. They stand in the cells of
//     a grid that stays where it is while the pump turns: beside, above and below the pump; over the pump only along the
//     picture's edge (zoomed in), and never over more than PILLS_OVER of it.
//   - Many parts: the picked part, then the costliest get a pill, as many as leave room for the circles of the others
//     (`placeNumbers`, which keep off the pills). While the view moves the number of pills only goes down.
//
//   - A click on a pill is onPrice, on a circle onPick.
//
// How to wire it (MeshViewer.tsx)
//   1. Parent (CostPumpStage): `const [numbers, setNumbers] = useState(false)`, given on as `pump.numbers`. Button
//      "Show numbers" / "Hide numbers" with aria-pressed, icon `ListOrdered` (lucide-react). The parts list shows the same
//      number: put `{p.seq}` in the coloured dot (size-5, text colour `inkOn(partColour(p.seq))`).
//   2. Give the viewer one more empty layer after the arrow's name, which React leaves alone:
//      `<div ref={numbersBox} className="pointer-events-none absolute inset-0 overflow-hidden" />`
//   3. In the big effect, for a whole pump: `const numbers = createPartNumbers({ host: numbersBox.current, canvas, layout,
//      colourOf, nameOf, onPick: (part) => pumpRef.current?.onPick(part) })` (nameOf: the parts' names, a new field of
//      PumpView; keep the function the same between renders, or read it from pumpRef). In the cleanup: `numbers.dispose()`.
//   4. At the end of render(): `numbers.update(camera, { width: width(), height: height(), share: whole.share, picked,
//      shown: !!pumpRef.current?.numbers, keepOut })`, picked = pumpRef.current?.selected. keepOut = `stageCorners(w, h)`,
//      plus the arrow's name ({ left: x, top: y, right: x + w, bottom: y + h } of calloutPlace) while a part is picked.
//      When `numbers` or `selected` changes, call render() (as select() does now).
//   5. "Download image": in snapshot(), right after render() with the paper background: `numbers.settle()`, then draw the
//      WebGL canvas on a 2D canvas of the same width and height (drawImage, before anything else is awaited), then
//      `numbers.paint(ctx, canvas.width / width(), designColours(dark))`, and take that canvas' toDataURL().
import type { PerspectiveCamera } from 'three'
import { num } from '../components/costShared'
import { inkOn } from './ink'
import type { PumpLayout, Triple } from './pumpLayout'
import type { Rect } from './pumpScene'

export type Side = 'top' | 'right' | 'bottom' | 'left'
interface At { x: number; y: number }
/** Column-major 4 x 4, as three.js keeps it: a point of the pump to the picture. */
type View = ArrayLike<number>

/** Where a part's line ends: a point (in the layout's own coordinates) on one of its pieces. */
export interface Anchor {
  part: number
  piece: number
  point: Triple
  /** The surface's direction there; null for a part hidden inside. */
  normal: Triple | null
  /** How many grid cells show the part (0 = hidden inside). */
  cells: number
}

/** An anchor in the picture. */
export interface Spot extends At { part: number; seen: boolean; cells: number }

export interface Balloon extends At {
  part: number
  /** The circle's diameter, and the free room round its middle for a finger. */
  size: number
  touch: number
  /** The line from the circle's edge to the part; null when the circle lies on it. */
  line: { from: At; to: At } | null
  /** The part cannot be seen at the line's end. */
  dashed: boolean
  thin: boolean
  /** The part's price is one the person only tries. */
  trial?: boolean
  /** Number and price in one label of this width (`size` is its height); left out: a circle with the number. */
  pill?: { width: number; text: string }
}

/** What a part costs in one pump; null: not costed. */
export interface PartPrice { cost: number | null; trial: boolean }
export type PartPrices = ReadonlyMap<number, PartPrice>

/** What the next drawing needs to know so nothing jumps: the side and the place along the frame (0..1) of every circle. */
export type Kept = Map<number, { side: Side; along: number }>

/** The same for the labels with prices: also every pill's place, how many there were, and if the circles had a ring. */
export interface KeptLabels { circles: Kept; pills: Map<number, At>; most: number; ring: boolean }

export interface Placed { balloons: Balloon[]; kept: Kept; /** Parts without a circle for want of room. */ left: number[] }

export interface PartNumbersView {
  width: number
  height: number
  /** 0 = put together, 1 = apart (pumpScene's `share`). */
  share: number
  picked: number | null
  shown: boolean
  /** Places of the picture that are taken (buttons, the view's name). */
  keepOut?: Rect[]
  /** The cut's plane (cutView.ts): a x + b y + c z + d < 0 is cut away; null or left out: nothing is. */
  cut?: CutPlane | null
  /** Between the pump and the circles (OFF unless given: more when the sizes stand there). */
  off?: number
  /** Show the prices beside the numbers (the same map between drawings while they do not change). */
  prices?: PartPrices | null
}
export type CutPlane = readonly [number, number, number, number]

const GRID = 320
export const SETTLE_MS = 180
export const SIZES = [26, 22, 18]
const MANY = 24
const TOUCH = 44
const EDGE = 3 // between a circle and the picture's edge
const OFF = 16 // between the pump and the circles
/** A pill's height, the free room between two, and the share of the pump that pills may cover. */
export const PILL = 24
const PILL_GAP = 8
const PILLS_OVER = 0.12
const PILL_FONT = 12
const SIDES: Side[] = ['top', 'right', 'bottom', 'left']
const clamp = (v: number, low: number, high: number) => Math.max(low, Math.min(v, high))
const far = (a: At, b: At) => Math.hypot(a.x - b.x, a.y - b.y)

/** The corners of CostPumpStage's picture that are taken: the view's name, the parts button, the axis sign. */
export const stageCorners = (width: number, height: number): Rect[] => [
  { left: 0, top: 0, right: 104, bottom: 52 },
  { left: width - 146, top: 0, right: width, bottom: 56 },
  { left: 0, top: height - 72, right: 72, bottom: height },
]

// ------------------------------------------------------------------------------------------------ the camera

/** Where a camera shows a point. */
export function viewOf(camera: PerspectiveCamera): number[] {
  camera.updateMatrixWorld()
  const [p, v] = [camera.projectionMatrix.elements, camera.matrixWorldInverse.elements]
  return Array.from({ length: 16 }, (_, i) => {
    const [row, column] = [i % 4, i - (i % 4)]
    return p[row] * v[column] + p[row + 4] * v[column + 1] + p[row + 8] * v[column + 2] + p[row + 12] * v[column + 3]
  })
}

/** A point in pixels and its distance along the view; null behind the camera. */
function project(view: View, x: number, y: number, z: number, width: number, height: number): (At & { far: number }) | null {
  const w = view[3] * x + view[7] * y + view[11] * z + view[15]
  if (w <= 1e-6) return null
  return {
    x: (((view[0] * x + view[4] * y + view[8] * z + view[12]) / w + 1) / 2) * width,
    y: ((1 - (view[1] * x + view[5] * y + view[9] * z + view[13]) / w) / 2) * height,
    far: w,
  }
}

/** How far a piece stands from its place in the layout (as pumpScene's spread). */
function moveOf(layout: PumpLayout, piece: number, share: number): Triple {
  const { apart } = layout.pieces[piece]
  return [0, 1, 2].map((k) => -layout.centre[k] * (1 - share) + (apart[k] - layout.apartCentre[k]) * share) as Triple
}

/** How far a point is on the kept side of the cut (below 0: cut away). */
const kept3 = (cut: CutPlane | null | undefined, x: number, y: number, z: number) => {
  if (!cut) return 1
  const off = cut[0] * x + cut[1] * y + cut[2] * z + cut[3]
  return Math.abs(off) < 1e-3 ? 0 : off // mm: a point on the cut face itself is kept
}

/** The point of the cut's plane at a place of the picture; null when the line of sight does not meet it. */
function onCut(cut: CutPlane, view: View, x: number, y: number, width: number, height: number): Triple | null {
  const [sx, sy] = [(2 * x) / width - 1, 1 - (2 * y) / height]
  const row = (r: number, s: number) => [0, 4, 8, 12].map((c) => view[c + r] - s * view[c + 3])
  const [a, b, c] = [row(0, sx), row(1, sy), [...cut]]
  const det = (i: number, j: number, k: number) =>
    a[i] * (b[j] * c[k] - b[k] * c[j]) - a[j] * (b[i] * c[k] - b[k] * c[i]) + a[k] * (b[i] * c[j] - b[j] * c[i])
  const all = det(0, 1, 2)
  return Math.abs(all) < 1e-12 ? null : [-det(3, 1, 2) / all, -det(0, 3, 2) / all, -det(0, 1, 3) / all]
}

const inside = (at: At, width: number, height: number) => at.x >= 0 && at.y >= 0 && at.x <= width && at.y <= height

/** What the pump covers of the picture, from its pieces' boxes; null when nothing is in front of the camera. */
export function coverOf(layout: PumpLayout, view: View, width: number, height: number, share: number): Rect | null {
  const rect = { left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity }
  layout.pieces.forEach(({ box }, i) => {
    const move = moveOf(layout, i, share)
    for (let c = 0; c < 8; c += 1) {
      const at = project(view, (c & 1 ? box.max : box.min)[0] + move[0], (c & 2 ? box.max : box.min)[1] + move[1],
        (c & 4 ? box.max : box.min)[2] + move[2], width, height)
      if (!at) continue
      rect.left = Math.min(rect.left, at.x)
      rect.right = Math.max(rect.right, at.x)
      rect.top = Math.min(rect.top, at.y)
      rect.bottom = Math.max(rect.bottom, at.y)
    }
  })
  return rect.right >= rect.left ? rect : null
}

// ------------------------------------------------------------------------------------------------ the anchors

/** The point every part's line ends at, for a view that stands still. `last`: the anchors of the view before. */
export function findAnchors(layout: PumpLayout, view: View, eye: Triple, picture: Pick<PartNumbersView, 'width' | 'height' | 'share' | 'cut'>,
  last: Map<number, Anchor> = new Map()): Map<number, Anchor> {
  const { width, height, share, cut } = picture
  const scale = Math.min(1, GRID / Math.max(width, height))
  const [gw, gh] = [Math.max(2, Math.round(width * scale)), Math.max(2, Math.round(height * scale))]
  const near = new Float32Array(gw * gh) // 1 / distance: the greatest is in front
  const front = new Int32Array(gw * gh).fill(-1) // the piece in front
  const triangle = new Int32Array(gw * gh)
  const moves = layout.pieces.map((_, i) => moveOf(layout, i, share))
  // the corners of every piece in the grid: x, y, 1 / distance (0 = behind the camera); how far each is from the cut
  const sides = cut ? layout.pieces.map((piece) => new Float32Array(layout.meshes[piece.mesh].vertices.length / 3)) : null
  const drawn = layout.pieces.map((piece, i) => {
    const { vertices } = layout.meshes[piece.mesh]
    const m = piece.matrix
    const move = moves[i]
    const out = new Float32Array(vertices.length)
    for (let v = 0; v < vertices.length; v += 3) {
      const x = vertices[v]
      const y = vertices[v + 1]
      const z = vertices[v + 2]
      const px = m[0] * x + m[1] * y + m[2] * z + m[3] + move[0]
      const py = m[4] * x + m[5] * y + m[6] * z + m[7] + move[1]
      const pz = m[8] * x + m[9] * y + m[10] * z + m[11] + move[2]
      if (sides) sides[i][v / 3] = kept3(cut, px, py, pz)
      const w = view[3] * px + view[7] * py + view[11] * pz + view[15]
      if (w <= 1e-6) continue
      out[v] = (((view[0] * px + view[4] * py + view[8] * pz + view[12]) / w + 1) / 2) * gw
      out[v + 1] = ((1 - (view[1] * px + view[5] * py + view[9] * pz + view[13]) / w) / 2) * gh
      out[v + 2] = 1 / w
    }
    return out
  })
  // the cut faces: where the surfaces of a piece behind the plane count odd, the plane is inside it. 1 / distance is even
  // over a plane in the picture, so three places of it give all of them.
  const flips = cut ? new Uint8Array(gw * gh) : null
  const flat = cut && [[0, 0], [gw, 0], [0, gh]].map(([x, y]) => {
    const at = onCut(cut, view, x, y, gw, gh)
    const w = at && view[3] * at[0] + view[7] * at[1] + view[11] * at[2] + view[15]
    return w ? 1 / w : w == null ? 0 : NaN // NaN: seen exactly from its edge
  })
  drawn.forEach((p, piece) => { // the busiest loop of the file: plain numbers only, no small arrays
    const { indices } = layout.meshes[layout.pieces[piece].mesh]
    const side = sides?.[piece]
    const open = !!side && !!flips && side.some((s) => s < 0) && side.some((s) => s >= 0)
    if (open) flips.fill(0)
    for (let t = 0; t < indices.length; t += 3) {
      const a = indices[t] * 3
      const b = indices[t + 1] * 3
      const c = indices[t + 2] * 3
      const an = p[a + 2]
      const bn = p[b + 2]
      const cn = p[c + 2]
      if (!an || !bn || !cn) continue
      const sa = side ? side[a / 3] : 1
      const sb = side ? side[b / 3] : 1
      const sc = side ? side[c / 3] : 1
      if (sa < 0 && sb < 0 && sc < 0) continue
      const crossed = sa < 0 || sb < 0 || sc < 0
      const ax = p[a]
      const ay = p[a + 1]
      const bx = p[b] - ax
      const by = p[b + 1] - ay
      const cx = p[c] - ax
      const cy = p[c + 1] - ay
      const x0 = Math.max(0, Math.ceil(ax + Math.min(0, bx, cx) - 0.5))
      const x1 = Math.min(gw - 1, Math.floor(ax + Math.max(0, bx, cx) - 0.5))
      if (x0 > x1) continue
      const y0 = Math.max(0, Math.ceil(ay + Math.min(0, by, cy) - 0.5))
      const y1 = Math.min(gh - 1, Math.floor(ay + Math.max(0, by, cy) - 0.5))
      const area = bx * cy - by * cx
      if (y0 > y1 || Math.abs(area) < 1e-9) continue
      for (let y = y0; y <= y1; y += 1) {
        const dy = y + 0.5 - ay
        for (let x = x0; x <= x1; x += 1) {
          const dx = x + 0.5 - ax
          const kb = (dx * cy - dy * cx) / area
          const kc = (bx * dy - by * dx) / area
          if (kb < 0 || kc < 0 || kb + kc > 1) continue
          if (crossed && an * (1 - kb - kc) * sa + bn * kb * sb + cn * kc * sc < 0) continue
          const depth = an * (1 - kb - kc) + bn * kb + cn * kc
          const cell = y * gw + x
          if (open) flips![cell] ^= 1
          if (depth <= near[cell]) continue
          near[cell] = depth
          front[cell] = piece
          triangle[cell] = t
        }
      }
    }
    if (!open || !flat || flat.some(Number.isNaN)) return
    const [first, across, down] = flat
    for (let cell = 0; cell < flips.length; cell += 1) {
      if (!flips[cell]) continue
      const x = cell % gw
      const depth = first + ((across - first) * (x + 0.5)) / gw + ((down - first) * ((cell - x) / gw + 0.5)) / gh
      if (depth <= near[cell]) continue
      near[cell] = depth
      front[cell] = piece
      triangle[cell] = -1 // the cut face
    }
  })

  // how much of every piece is seen, its middle, and how deep every cell lies inside its piece's area (up to 4 cells)
  const seen = layout.pieces.map(() => ({ cells: 0, x: 0, y: 0 }))
  const deep = new Uint8Array(gw * gh)
  for (let cell = 0; cell < front.length; cell += 1) {
    const piece = front[cell]
    if (piece < 0) continue
    const x = cell % gw
    seen[piece].cells += 1
    seen[piece].x += x
    seen[piece].y += (cell - x) / gw
    const side = x > 0 && front[cell - 1] === piece ? deep[cell - 1] : 0
    const up = cell >= gw && front[cell - gw] === piece ? deep[cell - gw] : 0
    deep[cell] = Math.min(4, side + 1, up + 1)
  }
  for (let cell = front.length - 1; cell >= 0; cell -= 1) {
    const piece = front[cell]
    if (piece < 0) continue
    const side = cell % gw < gw - 1 && front[cell + 1] === piece ? deep[cell + 1] : 0
    const down = cell + gw < front.length && front[cell + gw] === piece ? deep[cell + gw] : 0
    deep[cell] = Math.min(deep[cell], side + 1, down + 1)
  }

  const pieces = new Map<number, number[]>()
  layout.pieces.forEach((p, i) => pieces.set(p.part, [...(pieces.get(p.part) ?? []), i]))
  const found = new Map<number, Anchor>()
  const wanted = new Map<number, { part: number; cells: number; cell: number; score: number }>() // by piece
  const corner = (piece: number, index: number): Triple => {
    const { vertices } = layout.meshes[layout.pieces[piece].mesh]
    const m = layout.pieces[piece].matrix
    const [x, y, z] = [vertices[index * 3], vertices[index * 3 + 1], vertices[index * 3 + 2]]
    return [0, 4, 8].map((r) => m[r] * x + m[r + 1] * y + m[r + 2] * z + m[r + 3]) as Triple
  }
  const showing = (anchor: Anchor) => {
    const [x, y, z] = anchor.point.map((v, k) => v + moves[anchor.piece][k])
    if (kept3(cut, x, y, z) < 0) return null
    return project(view, x, y, z, gw, gh)
  }
  for (const [part, own] of pieces) {
    const cells = own.reduce((sum, i) => sum + seen[i].cells, 0)
    const before = last.get(part)
    const at = before ? showing(before) : null
    const there = at && inside(at, gw - 1e-6, gh - 1e-6) ? Math.floor(at.y) * gw + Math.floor(at.x) : -1
    if (!cells) {
      if (before && there >= 0) { found.set(part, { ...before, normal: null, cells }); continue }
      // hidden inside: the corner nearest to the viewer, one in the picture if there is one
      let best = { piece: own[0], index: -1, depth: -1 }
      for (const piece of own) {
        const p = drawn[piece]
        for (let v = 0; v < p.length; v += 3) {
          if (sides && sides[piece][v / 3] < 0) continue
          const shown = p[v] >= 0 && p[v + 1] >= 0 && p[v] <= gw && p[v + 1] <= gh
          const depth = p[v + 2] + (shown ? 1e6 : 0)
          if (p[v + 2] && depth > best.depth) best = { piece, index: v / 3, depth }
        }
      }
      if (best.index < 0 && cut) continue // cut away completely
      found.set(part, { part, piece: best.piece, point: corner(best.piece, Math.max(best.index, 0)), normal: null, cells })
      continue
    }
    const piece = own.reduce((a, b) => (seen[b].cells > seen[a].cells ? b : a))
    if (before?.normal && at && there >= 0 && front[there] === before.piece && 1 / at.far > near[there] * 0.985
      && seen[before.piece].cells > 0.4 * seen[piece].cells) { // it can still be seen: it stays
      found.set(part, { ...before, cells })
      continue
    }
    wanted.set(piece, { part, cells, cell: -1, score: -Infinity })
  }
  if (wanted.size) {
    for (let cell = 0; cell < front.length; cell += 1) {
      const want = wanted.get(front[cell])
      if (!want) continue
      const { cells, x, y } = seen[front[cell]]
      const off = Math.hypot((cell % gw) - x / cells, Math.floor(cell / gw) - y / cells)
      const score = deep[cell] - off / Math.sqrt(cells)
      if (score > want.score) Object.assign(want, { cell, score })
    }
  }
  for (const [piece, { part, cells, cell }] of wanted) {
    const p = drawn[piece]
    if (cut && triangle[cell] < 0) {
      const at = onCut(cut, view, (cell % gw) + 0.5, Math.floor(cell / gw) + 0.5, gw, gh)
      if (at) found.set(part, { part, piece, point: at.map((v, k) => v - moves[piece][k]) as Triple, normal: [-cut[0], -cut[1], -cut[2]], cells })
      continue
    }
    const { indices } = layout.meshes[layout.pieces[piece].mesh]
    const three = [0, 1, 2].map((k) => indices[triangle[cell] + k])
    const [a, b, c] = three.map((i) => ({ x: p[i * 3], y: p[i * 3 + 1], near: p[i * 3 + 2] }))
    const [x, y] = [(cell % gw) + 0.5, Math.floor(cell / gw) + 0.5]
    const area = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)
    const kb = ((x - a.x) * (c.y - a.y) - (y - a.y) * (c.x - a.x)) / area
    const kc = ((b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x)) / area
    const shares = [(1 - kb - kc) * a.near, kb * b.near, kc * c.near] // even in space, not in the picture
    const all = shares[0] + shares[1] + shares[2]
    const [A, B, C] = three.map((i) => corner(piece, i))
    const point = [0, 1, 2].map((k) => (A[k] * shares[0] + B[k] * shares[1] + C[k] * shares[2]) / all) as Triple
    const [u, v] = [B, C].map((q) => q.map((n, k) => n - A[k]))
    const normal: Triple = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
    const facing = normal.reduce((sum, n, k) => sum + n * (eye[k] - point[k] - moves[piece][k]), 0)
    found.set(part, { part, piece, point, normal: facing < 0 ? normal.map((n) => -n) as Triple : normal, cells })
  }
  return found
}

/** The anchors in the picture as the camera stands now; the ones outside it are left out. */
export function spotsOf(layout: PumpLayout, anchors: Map<number, Anchor>, view: View, eye: Triple,
  picture: Pick<PartNumbersView, 'width' | 'height' | 'share' | 'cut'>): Spot[] {
  const spots: Spot[] = []
  for (const { part, piece, point, normal, cells } of anchors.values()) {
    const move = moveOf(layout, piece, picture.share)
    const [x, y, z] = point.map((v, k) => v + move[k])
    const at = project(view, x, y, z, picture.width, picture.height)
    if (!at || !inside(at, picture.width, picture.height)) continue
    const seen = !!normal && kept3(picture.cut, x, y, z) >= 0 && normal[0] * (eye[0] - x) + normal[1] * (eye[1] - y) + normal[2] * (eye[2] - z) > 0
    spots.push({ part, x: at.x, y: at.y, seen, cells })
  }
  return spots
}

// ------------------------------------------------------------------------------------------------ the frame

/** The rounded frame the circles sit on, clockwise from the left end of its top side. */
function frameOf(rect: Rect, round: number) {
  const { left, top, right, bottom } = rect
  const r = Math.min(round, (right - left) / 2, (bottom - top) / 2)
  const [w, h, arc] = [right - left - 2 * r, bottom - top - 2 * r, (Math.PI / 2) * r]
  const length = 2 * (w + h) + 4 * arc
  const bend = (x: number, y: number, from: number, s: number) => {
    const angle = from + (r ? s / r : 0)
    return { x: x + r * Math.cos(angle), y: y + r * Math.sin(angle) }
  }
  return {
    length,
    at(place: number): At {
      let s = ((place % length) + length) % length
      if (s <= w) return { x: left + r + s, y: top }
      if ((s -= w) <= arc) return bend(right - r, top + r, -Math.PI / 2, s)
      if ((s -= arc) <= h) return { x: right, y: top + r + s }
      if ((s -= h) <= arc) return bend(right - r, bottom - r, 0, s)
      if ((s -= arc) <= w) return { x: right - r - s, y: bottom }
      if ((s -= w) <= arc) return bend(left + r, bottom - r, Math.PI / 2, s)
      if ((s -= arc) <= h) return { x: left, y: bottom - r - s }
      return bend(left + r, top + r, Math.PI, s - h)
    },
    /** The place on one side straight across from a point. */
    across(side: Side, { x, y }: At): number {
      const [i, j] = [clamp(x - left - r, 0, w), clamp(y - top - r, 0, h)]
      if (side === 'top') return i
      if (side === 'right') return w + arc + j
      if (side === 'bottom') return w + h + 2 * arc + (w - i)
      return 2 * w + h + 3 * arc + (h - j)
    },
  }
}
type Frame = ReturnType<typeof frameOf>

/** The free stretches of the frame laid end to end (0..length). `closed`: the frame is free all round. */
function freeOf(frame: Frame, taken: Rect[], step: number) {
  const blocked = (s: number) => {
    const { x, y } = frame.at(s)
    return taken.some((r) => x > r.left && x < r.right && y > r.top && y < r.bottom)
  }
  const count = Math.max(8, Math.ceil(frame.length / 4))
  const marks = Array.from({ length: count }, (_, i) => blocked((i / count) * frame.length))
  if (!marks.includes(true)) return { closed: true, length: frame.length, place: (at: number) => at, along: (s: number) => s }
  const edge = (from: number, to: number) => { // where free turns to taken, or back
    const was = blocked(from)
    for (let i = 0; i < 9; i += 1) {
      const half = (from + to) / 2
      if (blocked(half) === was) from = half
      else to = half
    }
    return was ? to : from
  }
  const start = marks.indexOf(true)
  const stretches: { from: number; to: number }[] = []
  let open: number | null = null
  for (let i = start; i < start + count; i += 1) {
    const [s, next] = [(i / count) * frame.length, ((i + 1) / count) * frame.length]
    const [now, then] = [marks[i % count], marks[(i + 1) % count]]
    if (now && !then) open = edge(s, next)
    if (!now && then && open != null) { stretches.push({ from: open, to: edge(s, next) }); open = null }
  }
  // two circles on both sides of a small gap must not touch: every gap is at least one step
  stretches.forEach((one, i) => {
    const next = stretches[(i + 1) % stretches.length]
    const gap = next.from + (i + 1 === stretches.length ? frame.length : 0) - one.to
    if (gap < step) { one.to -= (step - gap) / 2; next.from += (step - gap) / 2 }
  })
  const free = stretches.filter((one) => one.to >= one.from)
  const length = free.reduce((sum, one) => sum + one.to - one.from, 0)
  return {
    closed: false,
    length: free.length ? length : -1,
    place(at: number): number {
      let rest = at
      for (const one of free) {
        if (rest <= one.to - one.from) return one.from + rest
        rest -= one.to - one.from
      }
      return free[free.length - 1]?.to ?? 0
    },
    /** The free place nearest to a place of the frame. */
    along(s: number): number {
      let [before, best, nearest] = [0, 0, Infinity]
      for (const one of free) {
        for (const turn of [s, s + frame.length, s - frame.length]) {
          const at = clamp(turn, one.from, one.to)
          if (Math.abs(at - turn) < nearest) { nearest = Math.abs(at - turn); best = before + at - one.from }
        }
        before += one.to - one.from
      }
      return best
    },
  }
}

/** Places at least `step` apart in the given order, as near as can be to the wanted ones, within 0..`length`. */
export function spreadOut(wanted: number[], step: number, length: number): number[] {
  const pools: { sum: number; count: number }[] = []
  wanted.forEach((want, i) => {
    pools.push({ sum: want - i * step, count: 1 })
    while (pools.length > 1) {
      const [a, b] = pools.slice(-2)
      if (a.sum / a.count <= b.sum / b.count) break
      pools.splice(-2, 2, { sum: a.sum + b.sum, count: a.count + b.count })
    }
  })
  const last = Math.max(length - (wanted.length - 1) * step, 0)
  return pools.flatMap((p) => Array.from({ length: p.count }, () => clamp(p.sum / p.count, 0, last))).map((v, i) => v + i * step)
}

/** Two lines that cross (touching ends do not count). */
export function crosses(a: At, b: At, c: At, d: At): boolean {
  const turn = (p: At, q: At, r: At) => Math.sign((q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x))
  return turn(a, b, c) * turn(a, b, d) < 0 && turn(c, d, a) * turn(c, d, b) < 0
}

/** Where every circle and its line go. Pure: the same input gives the same picture. */
export function placeNumbers(spots: Spot[], cover: Rect, picture: { width: number; height: number; keepOut?: Rect[]; picked?: number | null; off?: number },
  last: Kept = new Map()): Placed {
  const { width, height, keepOut = [], picked = null, off = OFF } = picture
  const kept: Kept = new Map()
  if (!spots.length) return { balloons: [], kept, left: [] }
  const build = (size: number) => {
    const step = size * 1.15
    const inset = size / 2 + EDGE
    const across = (low: number, high: number, all: number) => { // round the pump, wide enough for circles on both sides, in the picture
      const wide = Math.max(high - low + size + 2 * off, 2.4 * step)
      const middle = (low + high) / 2
      const [from, to] = [Math.min(inset, all / 2), Math.max(all - inset, all / 2)]
      const a = clamp(middle - wide / 2, from, Math.max(from, to - 2.4 * step))
      return [a, clamp(middle + wide / 2, Math.min(to, a + 2.4 * step), to)]
    }
    const [left, right] = across(cover.left, cover.right, width)
    const [top, bottom] = across(cover.top, cover.bottom, height)
    const frame = frameOf({ left, top, right, bottom }, step)
    const r = size / 2 + 2
    const free = freeOf(frame, keepOut.map((k) => ({ left: k.left - r, top: k.top - r, right: k.right + r, bottom: k.bottom + r })), step)
    const holds = free.length < 0 ? 0 : Math.floor(free.length / step + 1e-9) + (free.closed ? 0 : 1)
    return { size, step, frame, free, holds }
  }
  let made = build(SIZES[0])
  for (const size of SIZES.slice(1)) if (made.holds < spots.length) made = build(size)
  const { size, step, frame, free, holds } = made
  const rank = (s: Spot) => (s.part === picked ? 1e9 : s.cells)
  const byRank = [...spots].sort((a, b) => rank(b) - rank(a) || a.part - b.part)
  const left = byRank.slice(holds).map((s) => s.part).sort((a, b) => a - b)
  const used = byRank.slice(0, holds).sort((a, b) => a.part - b.part)
  if (!used.length) return { balloons: [], kept, left }
  const apart = clamp((0.6 * free.length) / used.length, step, Math.max(step, TOUCH + 3))

  // the side of every circle: the nearest, not where many are already; one that has a side keeps it unless it is far
  const chosen = new Map<number, { side: Side; at: number }>()
  const choices = new Map(used.map((spot) => [spot.part, SIDES.map((side) => {
    const at = free.along(frame.across(side, spot))
    return { side, at, long: far(spot, frame.at(free.place(at))) }
  })]))
  for (const spot of used) {
    const own = choices.get(spot.part)!
    const now = own.find((c) => c.side === last.get(spot.part)?.side)
    if (now && now.long <= Math.min(...own.map((c) => c.long)) * 1.3 + 30) chosen.set(spot.part, now)
  }
  for (const spot of used) {
    if (chosen.has(spot.part)) continue
    const taken = [...chosen.values()]
    const cost = (c: { at: number; long: number }) => c.long + 0.6 * apart * taken.filter((o) => Math.abs(o.at - c.at) < apart).length
    chosen.set(spot.part, choices.get(spot.part)!.reduce((a, b) => (cost(b) < cost(a) ? b : a)))
  }

  // in their order along the frame; two that are nearly level keep the order they had
  const line = used.map((spot) => ({ spot, ...chosen.get(spot.part)! })).sort((a, b) => a.at - b.at || a.spot.part - b.spot.part)
  for (let i = 1; i < line.length; i += 1) {
    const [a, b] = [line[i - 1], line[i]]
    const [was, is] = [last.get(a.spot.part), last.get(b.spot.part)]
    if (!was || !is || b.at - a.at > apart / 2) continue
    const by = is.along - was.along
    if (by < 0 && by > -0.25) [line[i - 1], line[i]] = [b, a]
  }
  let places: number[]
  if (free.closed) { // all round: opened at the widest gap
    let [cut, widest] = [0, -Infinity]
    line.forEach((one, i) => {
      const next = i + 1 < line.length ? line[i + 1].at : line[0].at + free.length
      if (next - one.at > widest) { widest = next - one.at; cut = i }
    })
    const order = [...line.slice(cut + 1), ...line.slice(0, cut + 1)]
    const from = line[cut].at + widest / 2
    const wanted = order.map((one) => (((one.at - from) % free.length) + free.length) % free.length)
    places = spreadOut(wanted, apart, free.length - apart).map((v) => (v + from) % free.length)
    line.splice(0, line.length, ...order)
  } else places = spreadOut(line.map((one) => one.at), apart, free.length)

  // lines that cross change places; every change makes the lines shorter, so this ends
  const at = places.map((p) => frame.at(free.place(p)))
  for (let changed = true, round = 0; changed && round < 200; round += 1) {
    changed = false
    for (let i = 0; i < line.length; i += 1) {
      for (let j = i + 1; j < line.length; j += 1) {
        if (!crosses(line[i].spot, at[i], line[j].spot, at[j])) continue
        ;[at[i], at[j]] = [at[j], at[i]]
        ;[places[i], places[j]] = [places[j], places[i]]
        changed = true
      }
    }
  }
  const touch = Math.floor(Math.max(size, Math.min(TOUCH, apart * 0.95)))
  const balloons = line.map(({ spot, side }, i): Balloon => {
    kept.set(spot.part, { side, along: places[i] / Math.max(free.length, 1) })
    const long = far(at[i], spot)
    const share = size / 2 / (long || 1)
    const from = { x: at[i].x + (spot.x - at[i].x) * share, y: at[i].y + (spot.y - at[i].y) * share }
    return {
      part: spot.part, ...at[i], size, touch, line: long > size / 2 + 2 ? { from, to: { x: spot.x, y: spot.y } } : null,
      dashed: !spot.seen && spot.part !== picked, thin: used.length > MANY,
    }
  })
  return { balloons: balloons.sort((a, b) => a.part - b.part), kept, left }
}

// ------------------------------------------------------------------------------------------------ the prices

export const priceText = (cost: number | null) => (cost == null ? 'not costed' : `INR ${num(Math.round(cost), 0)}`)
const pillText = (part: number, { cost }: PartPrice) => `${part} · ${priceText(cost)}`
const TRIAL = ' trial'

/** How wide a pill is: its words in the app's font (semibold Poppins, a wide one), measured by kind of letter. */
export function pillWidth(text: string, trial: boolean): number {
  let em = 0
  for (const c of trial ? text + TRIAL : text) em += /[0-9]/.test(c) ? 0.68 : /[A-Z]/.test(c) ? 0.72 : /[a-z]/.test(c) ? 0.6 : 0.3
  return Math.ceil(em * PILL_FONT) + 20
}

const meet = (a: Rect, b: Rect) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top
const rectOf = ({ x, y }: At, w: number, h: number): Rect => ({ left: x - w / 2, top: y - h / 2, right: x + w / 2, bottom: y + h / 2 })
const wider = (r: Rect, by: number): Rect => ({ left: r.left - by, top: r.top - by, right: r.right + by, bottom: r.bottom + by })
/** A line that runs through a rectangle (or ends in it). */
const through = (a: At, b: At, r: Rect) => (a.x > r.left && a.x < r.right && a.y > r.top && a.y < r.bottom)
  || crosses(a, b, { x: r.left, y: r.top }, { x: r.right, y: r.bottom }) || crosses(a, b, { x: r.left, y: r.bottom }, { x: r.right, y: r.top })

type LabelPicture = Parameters<typeof placeNumbers>[2] & { prices: PartPrices }

/** Pills for the first of `ranked`, as many as fit. `ring`: they leave the circles their place next to the pump. */
function placePills(ranked: Spot[], cover: Rect, { width, height, keepOut = [], picked = null, off = OFF }: LabelPicture, wide: number,
  ring: boolean, last: Map<number, At>): Map<number, At> {
  const line = (all: number, one: number) => { // the middles of the cells: from edge to edge
    const count = Math.floor((all - 2 * EDGE + PILL_GAP) / (one + PILL_GAP))
    if (count < 2) return count ? [all / 2] : []
    return Array.from({ length: count }, (_, i) => EDGE + one / 2 + (i * (all - 2 * EDGE - one)) / (count - 1))
  }
  const [columns, rows] = [line(width, wide), line(height, PILL)]
  const taken = keepOut.map((k) => wider(k, 3))
  const pump = wider(cover, ring ? off + SIZES[0] + 8 : off)
  const cells = rows.flatMap((y, j) => columns.map((x, i) => {
    const rect = rectOf({ x, y }, wide, PILL)
    const edge = j === 0 || j === rows.length - 1 || (columns.length > 2 && (i === 0 || i === columns.length - 1))
    return { x, y, rect, over: meet(rect, pump), edge }
  })).filter((c) => (!c.over || c.edge || picked != null) && !taken.some((k) => meet(c.rect, k)))
  const seen = { w: Math.min(cover.right, width) - Math.max(cover.left, 0), h: Math.min(cover.bottom, height) - Math.max(cover.top, 0) }
  let over = Math.max(1, Math.floor((PILLS_OVER * Math.max(seen.w, 0) * Math.max(seen.h, 0)) / (wide * PILL)))
  type Cell = (typeof cells)[number]
  const free = new Set(cells)
  const chosen = new Map<number, Cell>()
  const take = (spot: Spot, cell: Cell) => {
    chosen.set(spot.part, cell)
    free.delete(cell)
    if (cell.over) over -= 1
  }
  const can = (spot: Spot, c: Cell) => !c.over || (over > 0 && (c.edge || spot.part === picked))
  const long = (spot: Spot, c: Cell) => Math.hypot(Math.max(c.rect.left - spot.x, 0, spot.x - c.rect.right), Math.max(c.rect.top - spot.y, 0, spot.y - c.rect.bottom))
    + (c.over ? (c.edge ? 150 : 400) : 0)
  // a pill that has a place keeps it unless another is clearly nearer
  const held = new Set<Cell>()
  for (const spot of ranked) {
    const was = last.get(spot.part)
    const now = was && cells.find((c) => Math.abs(c.x - was.x) < wide / 2 && Math.abs(c.y - was.y) < PILL / 2)
    if (!now) continue
    held.add(now)
    if (!free.has(now) || !can(spot, now)) continue
    const nearest = Math.min(...cells.filter((c) => can(spot, c)).map((c) => long(spot, c)))
    if (long(spot, now) <= nearest * 1.6 + 60) take(spot, now)
  }
  const spotOf = new Map(ranked.map((s) => [s.part, s]))
  for (const spot of ranked) {
    if (chosen.has(spot.part)) continue
    const lines = [...chosen].map(([part, cell]) => ({ from: spotOf.get(part)!, cell }))
    let [best, least]: [Cell | null, number] = [null, Infinity]
    for (const c of free) {
      if (!can(spot, c)) continue
      let cost = long(spot, c) + (held.has(c) ? 40 : 0)
      if (cost >= least) continue
      for (const { from, cell } of lines) {
        if (crosses(spot, c, from, cell)) cost += 80
        if (through(spot, c, cell.rect) || through(from, cell, c.rect)) cost += 250
      }
      if (cost < least) { best = c; least = cost }
    }
    if (best) take(spot, best)
    else if (spot.part !== picked) break // the places are all taken: what follows is cheaper
  }
  // lines that cross change places; every change makes the lines shorter, so this ends
  const own = [...chosen.keys()]
  for (let changed = true, round = 0; changed && round < 100; round += 1) {
    changed = false
    for (let i = 0; i < own.length; i += 1) {
      for (let j = i + 1; j < own.length; j += 1) {
        const [a, b] = [chosen.get(own[i])!, chosen.get(own[j])!]
        if (!crosses(spotOf.get(own[i])!, a, spotOf.get(own[j])!, b)) continue
        chosen.set(own[i], b)
        chosen.set(own[j], a)
        changed = true
      }
    }
  }
  return new Map([...chosen].map(([part, { x, y }]) => [part, { x, y }]))
}

/** The labels with prices: pills for the picked and the costliest parts, circles for those without room for one, and only
 *  then none. `still`: the view stands still, so there may be more pills than before. */
export function placeLabels(spots: Spot[], cover: Rect, picture: LabelPicture, last?: KeptLabels | null, still = true): Omit<Placed, 'kept'> & { kept: KeptLabels } {
  const { prices, picked = null, keepOut = [] } = picture
  const priceOf = (part: number) => prices.get(part) ?? { cost: null, trial: false }
  const wide = Math.max(0, ...[...prices].map(([part, price]) => pillWidth(pillText(part, price), price.trial)))
  const rank = (s: Spot) => (s.part === picked ? Infinity : priceOf(s.part).cost ?? -1)
  const ranked = spots.filter((s) => prices.has(s.part)).sort((a, b) => (rank(a) === rank(b) ? b.cells - a.cells || a.part - b.part : rank(b) - rank(a)))
  const circles = last?.circles ?? new Map()
  const place = (count: number, ring: boolean) => {
    const at = placePills(ranked.slice(0, count), cover, picture, wide, ring, last?.pills ?? new Map())
    const rest = spots.filter((s) => !at.has(s.part))
    const numbers = placeNumbers(rest, cover, { ...picture, keepOut: [...keepOut, ...[...at.values()].map((p) => wider(rectOf(p, wide, PILL), 1))] }, circles)
    return { at, numbers, ring }
  }
  const least = ranked[0]?.part === picked ? 1 : 0
  const all = still || !last ? ranked.length : Math.min(ranked.length, Math.max(last.most, least))
  let made = place(all, !still && !!last?.ring)
  if (made.at.size < spots.length) {
    const allowed = placeNumbers(spots, cover, picture).left.length // what the numbers alone would leave out
    /** Fewer pills until every circle has room. */
    const fewer = (first: typeof made) => {
      let [one, most] = [first, all]
      while (one.numbers.left.length > allowed && most > least) {
        most = Math.max(least, Math.min(one.at.size, Math.floor(most * 0.8)) - (one.at.size === most ? 1 : 0))
        one = place(most, first.ring)
      }
      return one
    }
    const own = fewer(made)
    const other = still ? fewer(place(all, true)) : own
    const lost = other.numbers.left.length - own.numbers.left.length
    made = lost < 0 || (lost === 0 && other.at.size >= own.at.size) ? other : own // the more prices the better
  }
  const { at, numbers, ring } = made
  const thin = spots.length > MANY
  const balloons = numbers.balloons.map((b): Balloon => ({ ...b, thin, trial: priceOf(b.part).trial }))
  for (const spot of ranked) {
    const middle = at.get(spot.part)
    if (!middle) continue
    const price = priceOf(spot.part)
    const text = pillText(spot.part, price)
    const width = pillWidth(text, price.trial)
    const [dx, dy] = [spot.x - middle.x, spot.y - middle.y]
    const share = Math.min(width / 2 / (Math.abs(dx) || 1e-9), PILL / 2 / (Math.abs(dy) || 1e-9)) // where the line leaves the pill
    balloons.push({
      part: spot.part, ...middle, size: PILL, touch: PILL, dashed: !spot.seen && spot.part !== picked, thin, trial: price.trial, pill: { width, text },
      line: share < 1 ? { from: { x: middle.x + dx * share, y: middle.y + dy * share }, to: { x: spot.x, y: spot.y } } : null,
    })
  }
  return { balloons: balloons.sort((a, b) => a.part - b.part), left: numbers.left, kept: { circles: numbers.kept, pills: at, most: at.size, ring } }
}

// ------------------------------------------------------------------------------------------------ the drawing

const lineWidth = (b: Balloon, picked: boolean) => (picked ? 1.75 : b.thin ? 0.75 : 1.1)
const fontSize = (size: number, part: number) => Math.round(size * (part > 99 ? 0.38 : 0.48))

/** The circles on a 2D canvas (the "Download image" PNG). `scale`: canvas pixels for one pixel of the picture. */
export function paintNumbers(ctx: CanvasRenderingContext2D, balloons: Balloon[], scale: number,
  look: { colourOf: (part: number) => string; picked: number | null; edge: string; paper: string; trial?: string }): void {
  ctx.save()
  ctx.scale(scale, scale)
  for (const b of balloons) {
    if (!b.line) continue
    ctx.globalAlpha = b.dashed ? 0.45 : 0.8
    ctx.strokeStyle = look.edge
    ctx.fillStyle = look.edge
    ctx.lineWidth = lineWidth(b, b.part === look.picked)
    ctx.setLineDash(b.dashed ? [3, 3] : [])
    ctx.beginPath()
    ctx.moveTo(b.line.from.x, b.line.from.y)
    ctx.lineTo(b.line.to.x, b.line.to.y)
    ctx.stroke()
    ctx.beginPath()
    ctx.arc(b.line.to.x, b.line.to.y, 2, 0, 2 * Math.PI)
    ctx.fill()
  }
  ctx.globalAlpha = 1
  ctx.setLineDash([])
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (const b of balloons) {
    const colour = look.colourOf(b.part)
    const picked = b.part === look.picked
    const r = b.size / 2 - 0.75
    ctx.beginPath()
    if (b.pill) { // two half circles and the straight sides between them
      const side = b.pill.width / 2 - b.size / 2
      ctx.arc(b.x - side, b.y, r, Math.PI / 2, 1.5 * Math.PI)
      ctx.arc(b.x + side, b.y, r, -Math.PI / 2, Math.PI / 2)
      ctx.closePath()
    } else ctx.arc(b.x, b.y, r, 0, 2 * Math.PI)
    ctx.fillStyle = picked ? colour : look.paper
    ctx.fill()
    ctx.strokeStyle = b.trial ? look.trial ?? look.edge : picked ? look.edge : colour
    ctx.lineWidth = b.trial ? 2 : 1.5
    if (b.trial) ctx.setLineDash([4, 3])
    ctx.stroke()
    if (b.trial) ctx.setLineDash([])
    ctx.fillStyle = picked ? inkOn(colour) : look.edge
    if (b.pill) {
      ctx.font = `600 ${PILL_FONT}px Poppins, "Segoe UI", sans-serif`
      if (!b.trial) { ctx.fillText(b.pill.text, b.x, b.y + 0.5); continue }
      const [text, word] = [ctx.measureText(b.pill.text).width, ctx.measureText(TRIAL).width]
      ctx.textAlign = 'left'
      ctx.fillText(b.pill.text, b.x - (text + word) / 2, b.y + 0.5)
      if (!picked) ctx.fillStyle = look.trial ?? look.edge
      ctx.fillText(TRIAL, b.x + (text - word) / 2, b.y + 0.5)
      ctx.textAlign = 'center'
      continue
    }
    ctx.font = `600 ${fontSize(b.size, b.part)}px system-ui, sans-serif`
    ctx.fillText(String(b.part), b.x, b.y + 0.5)
  }
  ctx.restore()
}

export interface PartNumbers {
  /** After every drawing of the pump. */
  update: (camera: PerspectiveCamera, view: PartNumbersView) => void
  /** Looks for the parts at once instead of when the view has been still (before a picture is saved). */
  settle: () => void
  paint: (ctx: CanvasRenderingContext2D, scale: number, colours: { edge: string; paper: string; trial?: string }) => void
  dispose: () => void
}

/** The circles over the pump: buttons and lines in `host`, an empty layer exactly over the canvas. */
export function createPartNumbers({ host, canvas, layout, colourOf, nameOf, onPick, onPrice = onPick }: {
  host: HTMLElement
  /** The pump's canvas: the wheel over a circle still zooms. */
  canvas?: HTMLElement
  layout: PumpLayout
  colourOf: (part: number) => string
  nameOf: (part: number) => string
  onPick: (part: number) => void
  /** A click on a label that shows the price; left out: the same as on a number. */
  onPrice?: (part: number) => void
}): PartNumbers {
  const SVG = 'http://www.w3.org/2000/svg'
  const layer = document.createElement('div')
  layer.className = 'pointer-events-none absolute inset-0 overflow-hidden'
  layer.setAttribute('role', 'group')
  layer.setAttribute('aria-label', 'Part numbers')
  layer.dataset.partNumbers = ''
  layer.hidden = true
  const svg = document.createElementNS(SVG, 'svg')
  svg.setAttribute('class', 'absolute inset-0 size-full')
  svg.setAttribute('aria-hidden', 'true')
  layer.append(svg)
  const parts = [...new Set(layout.pieces.map((p) => p.part))].sort((a, b) => a - b)
  const drawings = new Map(parts.map((part) => {
    const lines = document.createElementNS(SVG, 'g')
    const line = document.createElementNS(SVG, 'line')
    const dot = document.createElementNS(SVG, 'circle')
    line.setAttribute('class', 'stroke-heading')
    dot.setAttribute('class', 'fill-heading')
    dot.setAttribute('r', '2')
    lines.append(line, dot)
    svg.append(lines)
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'group pointer-events-auto absolute top-0 left-0 flex cursor-pointer touch-manipulation items-center justify-center '
      + 'rounded-full border-0 bg-transparent p-0 outline-none'
    button.dataset.partNumber = String(part)
    button.title = nameOf(part)
    button.setAttribute('aria-label', `Part ${part}: ${nameOf(part)}`)
    button.addEventListener('click', () => (button.dataset.label === 'price' ? onPrice : onPick)(part))
    const circle = document.createElement('span')
    circle.className = 'flex items-center justify-center rounded-full border-[1.5px] border-solid bg-card whitespace-pre leading-none font-semibold tabular-nums '
      + 'text-heading shadow-sm group-hover:ring-2 group-hover:ring-ring/50 group-focus-visible:ring-2 group-focus-visible:ring-ring'
    circle.textContent = String(part)
    button.append(circle)
    layer.append(button)
    return [part, { lines, line, dot, button, circle }] as const
  }))
  const wheel = (event: WheelEvent) => {
    if (!canvas) return
    event.preventDefault()
    canvas.dispatchEvent(new WheelEvent('wheel', event))
  }
  layer.addEventListener('wheel', wheel, { passive: false })
  host.append(layer)

  let now: (PartNumbersView & { view: number[]; eye: Triple }) | null = null
  let anchors: Map<number, Anchor> | null = null
  let lookedAt = '' // the view the anchors were looked for in
  let kept: Kept = new Map()
  let keptLabels: KeptLabels | null = null
  let balloons: Balloon[] = []
  let timer: ReturnType<typeof setTimeout> | null = null
  const keyOf = (v: NonNullable<typeof now>) => [...v.view.map((n) => n.toPrecision(7)), v.width, v.height, v.share, ...(v.cut ?? [])].join()

  /** The label's words, changed only when they are others. */
  const write = (part: number, button: HTMLElement, circle: HTMLElement, b: Balloon, price: PartPrice | undefined) => {
    const key = `${b.pill?.text ?? part}|${b.pill && b.trial ? TRIAL : ''}`
    if (circle.dataset.words !== key) {
      circle.dataset.words = key
      circle.textContent = b.pill?.text ?? String(part)
      if (b.pill && b.trial) {
        const word = document.createElement('span')
        word.textContent = TRIAL
        circle.append(word)
      }
    }
    const said = `Part ${part}: ${nameOf(part)}${price ? `, ${priceText(price.cost)}${price.trial ? ', trial price' : ''}` : ''}`
    if (button.getAttribute('aria-label') !== said) button.setAttribute('aria-label', said)
  }

  const draw = () => {
    if (!now || !anchors) return
    const { view, eye, width, height, share, picked, keepOut, off, prices } = now
    const cover = coverOf(layout, view, width, height, share)
    const spots = cover ? spotsOf(layout, anchors, view, eye, now) : []
    if (cover && prices) {
      const placed = placeLabels(spots, cover, { width, height, keepOut, picked, off, prices }, keptLabels, keyOf(now) === lookedAt)
      keptLabels = placed.kept
      balloons = placed.balloons
    } else if (cover) {
      const placed = placeNumbers(spots, cover, { width, height, keepOut, picked, off }, kept)
      kept = placed.kept
      balloons = placed.balloons
    } else balloons = []
    if (!prices) keptLabels = null
    const shown = new Map(balloons.map((b) => [b.part, b]))
    for (const [part, { lines, line, dot, button, circle }] of drawings) {
      const b = shown.get(part)
      button.hidden = !b
      button.style.display = b ? '' : 'none' // `flex` would win over `hidden`
      lines.setAttribute('visibility', b?.line ? 'visible' : 'hidden')
      if (!b) continue
      const on = part === picked
      const colour = colourOf(part)
      write(part, button, circle, b, prices?.get(part))
      button.dataset.label = b.pill ? 'price' : 'number'
      button.dataset.trial = b.trial ? 'yes' : 'no'
      const wide = b.pill?.width ?? b.touch
      button.style.width = `${wide}px`
      button.style.height = `${b.touch}px`
      button.style.transform = `translate(${(b.x - wide / 2).toFixed(1)}px, ${(b.y - b.touch / 2).toFixed(1)}px)`
      button.style.zIndex = on ? '1' : ''
      button.setAttribute('aria-pressed', String(on))
      circle.style.width = `${b.pill?.width ?? b.size}px`
      circle.style.height = `${b.size}px`
      circle.style.fontSize = `${b.pill ? PILL_FONT : fontSize(b.size, part)}px`
      circle.style.borderColor = b.trial ? 'var(--amber)' : on ? 'var(--head)' : colour
      circle.style.borderStyle = b.trial ? 'dashed' : ''
      circle.style.borderWidth = b.trial ? '2px' : ''
      circle.style.background = on ? colour : ''
      circle.style.color = on ? inkOn(colour) : ''
      const word = circle.querySelector('span')
      if (word) word.style.color = on ? '' : 'var(--amber)'
      if (!b.line) continue
      line.setAttribute('x1', b.line.from.x.toFixed(1))
      line.setAttribute('y1', b.line.from.y.toFixed(1))
      line.setAttribute('x2', b.line.to.x.toFixed(1))
      line.setAttribute('y2', b.line.to.y.toFixed(1))
      line.setAttribute('stroke-width', String(lineWidth(b, on)))
      line.setAttribute('stroke-dasharray', b.dashed ? '3 3' : 'none')
      dot.setAttribute('cx', b.line.to.x.toFixed(1))
      dot.setAttribute('cy', b.line.to.y.toFixed(1))
      lines.setAttribute('opacity', b.dashed ? '0.45' : '0.8')
    }
  }
  const stop = () => {
    if (timer != null) clearTimeout(timer)
    timer = null
  }
  const look = () => {
    stop()
    if (!now?.shown) return
    const key = keyOf(now)
    if (key === lookedAt) return
    lookedAt = key
    anchors = findAnchors(layout, now.view, now.eye, now, anchors ?? undefined)
    draw()
  }
  return {
    update(camera, view) {
      layer.hidden = !view.shown
      if (!view.shown) { stop(); now = null; balloons = []; keptLabels = null; return }
      const matrix = viewOf(camera)
      const world = camera.matrixWorld.elements
      now = { ...view, view: matrix, eye: [world[12], world[13], world[14]] }
      if (!anchors) { look(); return }
      draw()
      stop()
      if (keyOf(now) !== lookedAt) timer = setTimeout(look, SETTLE_MS)
    },
    settle: look,
    paint(ctx, scale, colours) { paintNumbers(ctx, balloons, scale, { colourOf, picked: now?.picked ?? null, ...colours }) },
    dispose() {
      stop()
      now = null
      layer.remove()
    },
  }
}
