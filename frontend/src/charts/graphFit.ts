// The 3D Knowledge graph's camera for a drawing of any size, 24-Dec (owner: "when it shows details it should not hide
// that graph"): Show / Hide details, full screen and the window change the drawing's size, never the cards' places -
// the camera moves so that every card, with its label, is in the drawing. Pure (no React, no three.js): fitView finds
// the nearest camera that shows them all from the same direction; wholeInView tells whether a camera shows them all.
export interface Vec {
  x: number
  y: number
  z: number
}

/** Where the camera stands and the point it looks at (and turns around). */
export interface CameraView {
  camera: Vec
  target: Vec
}

export interface DrawSize {
  width: number
  height: number
}

/** One thing to keep in the drawing: its place, how far it reaches there in the graph's units (a disc: r on every
 *  side) and in px (a label keeps its size on the screen). card: whose it is (labels of one card never "cover" it). */
export interface Reach extends Vec {
  card: string
  r: number
  drop?: number // units it hangs under its place on the screen (a label under its disc)
  px?: { left: number; right: number; up: number; down: number }
}

const NO_PX = { left: 0, right: 0, up: 0, down: 0 }
const sub = (a: Vec, b: Vec): Vec => ({ x: a.x - b.x, y: a.y - b.y, z: a.z - b.z })
const dot = (a: Vec, b: Vec) => a.x * b.x + a.y * b.y + a.z * b.z
const cross = (a: Vec, b: Vec): Vec => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x })
const unitOf = (a: Vec): Vec => {
  const long = Math.hypot(a.x, a.y, a.z) || 1
  return { x: a.x / long, y: a.y / long, z: a.z / long }
}

/** px per graph unit at a distance of 1. */
export function focalOf(height: number, fov = 50): number {
  return height / (2 * Math.tan((fov * Math.PI) / 360))
}

/** The camera's own directions: into the picture, right and up (it never rolls, as OrbitControls). */
function axes(view: CameraView) {
  const into = unitOf(sub(view.target, view.camera))
  const side = cross(into, { x: 0, y: 1, z: 0 })
  const right = Math.hypot(side.x, side.y, side.z) < 1e-6 ? { x: 1, y: 0, z: 0 } : unitOf(side)
  return { into, right, up: cross(right, into) }
}

/** The box each one takes on the screen, in px from the drawing's middle (y up); null: behind the camera. */
export function screenBoxes(items: Reach[], view: CameraView, size: DrawSize, fov = 50) {
  const { into, right, up } = axes(view)
  const focal = focalOf(size.height, fov)
  return items.map((item) => {
    const at = sub(item, view.camera)
    const depth = dot(at, into)
    if (depth <= 0) return null
    const k = focal / depth
    const px = item.px ?? NO_PX
    const x = dot(at, right) * k
    const y = (dot(at, up) - (item.drop ?? 0)) * k
    return { left: x - item.r * k - px.left, right: x + item.r * k + px.right, top: y + item.r * k + px.up, bottom: y - item.r * k - px.down }
  })
}

/** Does this camera show all of them whole, `pad` px clear of the drawing's edges? */
export function wholeInView(items: Reach[], view: CameraView, size: DrawSize, pad: number, fov = 50): boolean {
  const [w, h] = [size.width / 2 - pad, size.height / 2 - pad]
  return screenBoxes(items, view, size, fov).every((box) => box !== null
    && box.left >= -w && box.right <= w && box.top <= h && box.bottom >= -h)
}

/** Does the label of one card cover another card (its disc or its label) in this picture? */
export function coverEachOther(items: Reach[], view: CameraView, size: DrawSize, fov = 50): boolean {
  const boxes = screenBoxes(items, view, size, fov)
  return items.some((a, i) => {
    const one = boxes[i]
    if (!one || !a.px) return false
    return items.some((b, j) => {
      const two = boxes[j]
      if (!two || a.card === b.card) return false
      return Math.min(one.right, two.right) - Math.max(one.left, two.left) > 1 && Math.min(one.top, two.top) - Math.max(one.bottom, two.bottom) > 1
    })
  })
}

/** The nearest camera (never nearer than `nearest` from the point it turns around) that looks in the same direction as
 *  `from` and shows every one of them whole, `pad` px clear of the edges. centred: they stand in the middle of the
 *  drawing; else the camera moves aside only as far as it must. */
export function fitView(items: Reach[], from: CameraView, size: DrawSize,
  { nearest, pad, centred, fov = 50 }: { nearest: number; pad: number; centred: boolean; fov?: number }): CameraView {
  const { into, right, up } = axes(from)
  const focal = focalOf(size.height, fov)
  const [w, h] = [size.width / 2 - pad, size.height / 2 - pad]
  const all = items.map((item) => {
    const at = sub(item, from.target)
    const px = item.px ?? NO_PX
    // the share of the depth each side may use (a drawing smaller than a label: nearly none)
    const share = (half: number, used: number) => Math.max(2, half - used) / focal
    return { x: dot(at, right), y: dot(at, up) - (item.drop ?? 0), deep: dot(at, into), r: item.r,
      left: share(w, px.left), right: share(w, px.right), up: share(h, px.up), down: share(h, px.down) }
  })
  /** How far aside and up the camera may stand at this distance: from..to on each axis (from > to: too near). */
  const room = (far: number) => {
    const range = { x: [-Infinity, Infinity], y: [-Infinity, Infinity] }
    let seen = true
    for (const one of all) {
      const depth = one.deep + far
      if (depth <= one.r) seen = false
      range.x = [Math.max(range.x[0], one.x + one.r - one.right * depth), Math.min(range.x[1], one.x - one.r + one.left * depth)]
      range.y = [Math.max(range.y[0], one.y + one.r - one.up * depth), Math.min(range.y[1], one.y - one.r + one.down * depth)]
    }
    return { ...range, fits: seen && range.x[0] <= range.x[1] && range.y[0] <= range.y[1] }
  }
  let far = Math.max(1, nearest)
  if (all.length && !room(far).fits) {
    let near = far
    for (let i = 0; i < 30 && !room(far).fits; i++) {
      near = far
      far *= 1.5
    }
    for (let i = 0; i < 30; i++) {
      const half = (near + far) / 2
      if (room(half).fits) far = half
      else near = half
    }
  }
  const { x, y } = room(far)
  const pick = ([least, most]: number[]) => (!Number.isFinite(least) || !Number.isFinite(most) ? 0
    : centred ? (least + most) / 2 : Math.max(least, Math.min(most, 0)))
  const [dx, dy] = [pick(x), pick(y)]
  const target = { x: from.target.x + right.x * dx + up.x * dy, y: from.target.y + right.y * dx + up.y * dy, z: from.target.z + right.z * dx + up.z * dy }
  return { target, camera: { x: target.x - into.x * far, y: target.y - into.y * far, z: target.z - into.z * far } }
}

/** The same direction and distance, the camera moved aside by dx px (at the point it turns around): what is drawn there
 *  stays where it is on the screen when the drawing gets narrower or wider on its right. */
export function shiftView(view: CameraView, dx: number, height: number, fov = 50): CameraView {
  const { right } = axes(view)
  const away = sub(view.target, view.camera)
  const by = (dx * Math.hypot(away.x, away.y, away.z)) / focalOf(height, fov)
  const move = (at: Vec): Vec => ({ x: at.x + right.x * by, y: at.y + right.y * by, z: at.z + right.z * by })
  return { camera: move(view.camera), target: move(view.target) }
}

/** Are two views the same (within a small share of their distance)? */
export function sameView(a: CameraView, b: CameraView, share = 0.004): boolean {
  const far = Math.hypot(...Object.values(sub(a.camera, a.target)))
  const apart = (one: Vec, two: Vec) => Math.hypot(one.x - two.x, one.y - two.y, one.z - two.z)
  return apart(a.camera, b.camera) <= far * share && apart(a.target, b.target) <= far * share
}
