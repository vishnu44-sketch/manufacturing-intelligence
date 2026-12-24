// 23-Dec: a whole pump's pieces for the 3D view (no three.js here): every body at its place, the pump's main axis and
// where each piece goes when the parts are taken apart ("Separate parts"):
//   - the main axis (X, Y or Z) is the one the single parts are lined up on: X for a horizontal pump, Z for a vertical one;
//   - the pieces of one part at the same height of that axis stay together (a ring of screws), so they stay readable;
//   - the parts on the axis are laid out one after the other in their own order, with a gap; screws with their head on
//     one side come out on that side, just outside the part they hold (or in the joint, when a long body is in the way);
//   - what sits on the side (foot bolts, a nameplate, a valve) goes along with the body it sits on and moves away from it,
//     a bolt towards its head and a little outwards.
import type { CostPumpModel } from '../costTypes'

export type Triple = [number, number, number]
export interface Bounds { min: Triple; max: Triple }

/** One body: its part's number, its mesh, its place (3 rows of 4), its box and its move when the parts are apart. */
export interface PumpPiece { part: number; mesh: number; matrix: number[]; box: Bounds; apart: Triple }

/** The pump as it stands, and taken apart (both boxes are centred by the viewer: `centre` / `apartCentre`). */
export interface PumpLayout {
  meshes: CostPumpModel['meshes']
  pieces: PumpPiece[]
  axis: 0 | 1 | 2
  size: Triple
  centre: Triple
  apartSize: Triple
  apartCentre: Triple
}

const ALL = [0, 1, 2] as const
const GAP = 0.04 // of the pump's length, the least between two parts taken apart
const WIDE_GAP = 0.2 // of the wider of two neighbours: a big plate does not hide a small part behind it
const middle = (box: Bounds, k: number) => (box.min[k] + box.max[k]) / 2
const extent = (box: Bounds, k: number) => box.max[k] - box.min[k]
const volume = (box: Bounds) => ALL.reduce<number>((v, k) => v * extent(box, k), 1)

function union(boxes: Bounds[]): Bounds {
  return {
    min: ALL.map((k) => Math.min(...boxes.map((b) => b.min[k]))) as Triple,
    max: ALL.map((k) => Math.max(...boxes.map((b) => b.max[k]))) as Triple,
  }
}
const sizeOf = (box: Bounds) => ALL.map((k) => extent(box, k)) as Triple
const centreOf = (box: Bounds) => ALL.map((k) => middle(box, k)) as Triple
const median = (values: number[]) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)] ?? 0

/** Calls `each` with every corner of a body at its place. */
function corners(vertices: number[], m: number[], each: (at: Triple) => void): void {
  for (let i = 0; i < vertices.length; i += 3) {
    const [x, y, z] = [vertices[i], vertices[i + 1], vertices[i + 2]]
    each([0, 4, 8].map((r) => m[r] * x + m[r + 1] * y + m[r + 2] * z + m[r + 3]) as Triple)
  }
}

/** The side a screw's head is on along an axis (-1 / 1); 0 when both ends are the same or it is no screw. */
function headSide(meshes: CostPumpModel['meshes'], piece: PumpPiece, axis: number): number {
  const across = ALL.filter((k) => k !== axis)
  const long = extent(piece.box, axis)
  if (long < 1.2 * Math.max(...across.map((k) => extent(piece.box, k)))) return 0
  let [low, high] = [0, 0]
  corners(meshes[piece.mesh].vertices, piece.matrix, (at) => {
    const share = (at[axis] - piece.box.min[axis]) / long
    const wide = Math.max(...across.map((k) => Math.abs(at[k] - middle(piece.box, k))))
    if (share < 0.2) low = Math.max(low, wide)
    if (share > 0.8) high = Math.max(high, wide)
  })
  return high > low * 1.15 ? 1 : low > high * 1.15 ? -1 : 0
}

/** Pieces of one part that stay together when the parts are taken apart. */
interface Cluster { pieces: PumpPiece[]; box: Bounds }

function clusters(pieces: PumpPiece[], axis: number): Cluster[] {
  const found: Cluster[] = []
  for (const part of new Set(pieces.map((p) => p.part))) {
    let last: PumpPiece[] | null = null
    for (const piece of pieces.filter((p) => p.part === part).sort((a, b) => middle(a.box, axis) - middle(b.box, axis))) {
      const before = last?.[last.length - 1].box
      const shared = before ? Math.min(before.max[axis], piece.box.max[axis]) - Math.max(before.min[axis], piece.box.min[axis]) : 0
      if (last && before && shared > 0.5 * Math.min(extent(before, axis), extent(piece.box, axis))) last.push(piece)
      else found.push({ pieces: (last = [piece]), box: piece.box })
    }
  }
  return found.map((c) => ({ ...c, box: union(c.pieces.map((p) => p.box)) }))
}

/** The axis the single parts are lined up on; the longest side of the pump when that says nothing. */
function mainAxis(pieces: PumpPiece[], size: Triple): 0 | 1 | 2 {
  const single = pieces.filter((p) => pieces.filter((q) => q.part === p.part).length === 1)
  const spread = ALL.map((k) => {
    const at = single.map((p) => middle(p.box, k))
    return at.length > 1 ? Math.max(...at) - Math.min(...at) : 0
  })
  const by = Math.max(...spread) > 0.05 * Math.max(...size) ? spread : size
  return ALL.reduce((best, k) => (by[k] > by[best] ? k : best), 0 as 0 | 1 | 2)
}

/** Sets every piece's move for the pump taken apart along the axis. */
function takeApart(meshes: CostPumpModel['meshes'], pieces: PumpPiece[], axis: 0 | 1 | 2, length: number): void {
  const across = ALL.filter((k) => k !== axis)
  const gap = GAP * length
  const groups = clusters(pieces, axis)
  const single = groups.filter((g) => g.pieces.length === 1)
  const line = ALL.map((k) => median((single.length ? single : groups).map((g) => middle(g.box, k))))
  const round = (box: Bounds) => across.every((k) => box.min[k] <= line[k] && line[k] <= box.max[k])
  const plate = (box: Bounds) => extent(box, axis) < 0.1 * Math.min(...across.map((k) => extent(box, k)))
  let row = groups.filter((g) => round(g.box) || plate(g.box))
  if (!row.length) row = groups
  const side = groups.filter((g) => !row.includes(g))

  // in the order along the axis (the bigger one first when two sit at the same place), then the screws by their head
  row.sort((a, b) => {
    const by = middle(a.box, axis) - middle(b.box, axis)
    return Math.abs(by) > 0.005 * length ? by : volume(b.box) - volume(a.box)
  })
  const heads = new Map(row.filter((g) => g.pieces.length > 1).map((g) => [g, headSide(meshes, g.pieces[0], axis)] as const).filter(([, s]) => s))
  const order = row.filter((g) => !heads.has(g))
  for (const [screws, head] of heads) {
    const off = (p: PumpPiece) => Math.hypot(...across.map((k) => middle(p.box, k) - line[k]))
    const outer = screws.pieces.reduce((a, b) => (off(b) > off(a) ? b : a)).box
    const held = order.map((g, i) => ({ g, i })).filter(({ g }) => !heads.has(g)
      && g.box.min[axis] < screws.box.max[axis] && g.box.max[axis] > screws.box.min[axis]
      && across.every((k) => g.box.min[k] <= middle(outer, k) && middle(outer, k) <= g.box.max[k])).map(({ i }) => i)
    // a body that ends far past the heads (a motor over its flange's bolts) is not one the screws come out through
    const end = head < 0 ? screws.box.min[axis] : screws.box.max[axis]
    const past = (i: number) => (head < 0 ? end - order[i].box.min[axis] : order[i].box.max[axis] - end) > 1.5 * extent(outer, axis)
    const blocked = held.filter(past)
    const through = held.filter((i) => !past(i))
    const near = order.findIndex((g) => middle(g.box, axis) > middle(screws.box, axis))
    let at = near < 0 ? order.length : near
    if (through.length) at = head < 0 ? Math.min(...through) : Math.max(...through) + 1
    if (blocked.length) at = head < 0 ? Math.max(...blocked) + 1 : Math.min(...blocked)
    order.splice(at, 0, screws)
  }

  const along = new Map<Cluster, number>()
  const wide = (g?: Cluster) => (g ? Math.max(...across.map((k) => extent(g.box, k))) : 0)
  let next = 0
  for (const [i, group] of order.entries()) {
    along.set(group, next - group.box.min[axis])
    next += extent(group.box, axis) + Math.max(gap, WIDE_GAP * Math.max(wide(group), wide(order[i + 1])))
    for (const piece of group.pieces) piece.apart[axis] = along.get(group)!
  }
  for (const group of side) {
    const at = middle(group.box, axis)
    const far = (g: Cluster) => Math.max(g.box.min[axis] - at, at - g.box.max[axis], 0)
    const host = order.filter((g) => !heads.has(g)).sort((a, b) => far(a) - far(b) || volume(b.box) - volume(a.box))[0] ?? order[0]
    const away = across.reduce((a, b) => (Math.abs(middle(group.box, b) - line[b]) > Math.abs(middle(group.box, a) - line[a]) ? b : a))
    const head = group.pieces.length > 1 ? headSide(meshes, group.pieces[0], away) : 0
    const move = head ? head * 1.2 * extent(group.box, away)
      : (0.5 * extent(group.box, away) + gap) * Math.sign(middle(group.box, away) - line[away])
    for (const piece of group.pieces) {
      piece.apart[axis] = along.get(host) ?? 0
      piece.apart[away] = move
      const out = across.find((k) => k !== away)!
      const off = middle(piece.box, out) - line[out]
      if (head && Math.abs(off) > extent(piece.box, out)) piece.apart[out] = Math.sign(off) * 1.5 * extent(piece.box, out) // clear of the body
    }
  }
}

/** The pump's pieces, axis and both states; null when there is nothing to draw. */
export function pumpLayout(model: CostPumpModel | null): PumpLayout | null {
  if (!model || model.status !== 'ok' || !model.placements.length) return null
  const pieces = model.placements.map(({ part, mesh, matrix }): PumpPiece => {
    const box: Bounds = { min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] }
    corners(model.meshes[mesh].vertices, matrix, (at) => {
      for (const k of ALL) {
        box.min[k] = Math.min(box.min[k], at[k])
        box.max[k] = Math.max(box.max[k], at[k])
      }
    })
    return { part, mesh, matrix, box, apart: [0, 0, 0] }
  })
  const whole = union(pieces.map((p) => p.box))
  const size = sizeOf(whole)
  const axis = mainAxis(pieces, size)
  takeApart(model.meshes, pieces, axis, size[axis])
  const apart = union(pieces.map(({ box, apart: by }) => ({
    min: ALL.map((k) => box.min[k] + by[k]) as Triple, max: ALL.map((k) => box.max[k] + by[k]) as Triple,
  })))
  return { meshes: model.meshes, pieces, axis, size, centre: centreOf(whole), apartSize: sizeOf(apart), apartCentre: centreOf(apart) }
}
