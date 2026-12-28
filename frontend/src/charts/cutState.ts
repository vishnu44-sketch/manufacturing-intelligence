// 28-Dec: the cut view's state and its sensible start (no three.js here, so the page can use it without loading the 3D
// chunk; the drawing is cutView.ts, the buttons components/CutControl.tsx).
//   direction: the side one looks at the cut from, named like the view buttons: front = cut across Y (seen from -Y),
//              side = across X (seen from +X), top = across Z (seen from above);
//   position:  0-100, how deep the cut goes from that side; flip: the other half is taken away, the cut stays in place.
import type { PumpLayout, Triple } from './pumpLayout'

export type CutDirection = 'front' | 'side' | 'top'
export interface CutState { on: boolean; direction: CutDirection; position: number; flip: boolean }
export type CutMiddles = Record<CutDirection, number>

export const CUT_AXIS: Record<CutDirection, 0 | 1 | 2> = { side: 0, front: 1, top: 2 }
/** The cut starts at the low end of its axis (front, seen from -Y) or at the high end (side, top). */
export const FROM_LOW: Record<CutDirection, boolean> = { front: true, side: false, top: false }
/** At 0 and 100 a thin slice of the model's length is still in front of / behind the cut: never an empty picture. */
const INSET = 0.01

/** Where the cut is on its axis for a slider position. */
export function cutAt(low: number, high: number, direction: CutDirection, position: number): number {
  const depth = INSET + (1 - 2 * INSET) * (Math.min(Math.max(position, 0), 100) / 100)
  return FROM_LOW[direction] ? low + depth * (high - low) : high - depth * (high - low)
}

const DIRECTIONS: CutDirection[] = ['front', 'side', 'top'] // the first one wins when two show as much

/** The direction with the largest cut face among those that have the main axis in the cut. */
function bestDirection(size: Triple, main: 0 | 1 | 2): CutDirection {
  const area = (d: CutDirection) => size.reduce((a, v, k) => (k === CUT_AXIS[d] ? a : a * v), 1)
  return DIRECTIONS.filter((d) => CUT_AXIS[d] !== main).reduce((best, d) => (area(d) > area(best) * 1.05 ? d : best))
}

/** The slider position for each direction that goes through the pump's shaft line (the single parts' middle); 50 when
 *  that line is near an edge. */
export function cutMiddles(layout: PumpLayout, apart = false): CutMiddles {
  const size = apart ? layout.apartSize : layout.size
  const centre = apart ? layout.apartCentre : layout.centre
  const single = layout.pieces.filter((p) => layout.pieces.filter((q) => q.part === p.part).length === 1)
  const of = (direction: CutDirection) => {
    const k = CUT_AXIS[direction]
    if (k === layout.axis || !single.length || !(size[k] > 0)) return 50
    const at = single.map((p) => (p.box.min[k] + p.box.max[k]) / 2).sort((a, b) => a - b)[Math.floor(single.length / 2)]
    const share = (at - (centre[k] - size[k] / 2)) / size[k]
    const position = (((FROM_LOW[direction] ? share : 1 - share) - INSET) / (1 - 2 * INSET)) * 100
    return position >= 20 && position <= 80 ? Math.round(position) : 50
  }
  return { front: of('front'), side: of('side'), top: of('top') }
}

/** A pump's cut before the user has touched it: off, along the shaft, through its middle. */
export function pumpCut(layout: PumpLayout, apart = false): CutState {
  const direction = bestDirection(layout.size, layout.axis)
  return { on: false, direction, position: cutMiddles(layout, apart)[direction], flip: false }
}

/** Whether the cut has taken a part of the pump away completely (then there is nothing of it to show). */
export function isCutAway(layout: PumpLayout, cut: CutState, part: number, apart = false): boolean {
  if (!cut.on) return false
  const k = CUT_AXIS[cut.direction]
  const [size, centre] = apart ? [layout.apartSize, layout.apartCentre] : [layout.size, layout.centre]
  const at = cutAt(centre[k] - size[k] / 2, centre[k] + size[k] / 2, cut.direction, cut.position)
  const above = FROM_LOW[cut.direction] !== cut.flip // the kept half
  return layout.pieces.filter((p) => p.part === part).every(({ box, apart: by }) => {
    const move = apart ? by[k] : 0
    return above ? box.max[k] + move <= at : box.min[k] + move >= at
  })
}

/** A single part's cut before the user has touched it: its main axis is the side that differs most from the other two (a shaft's length, a
 *  disc's thickness), so a round part is cut through its centre line. */
export function partCut(size: Triple): CutState {
  const alone = (k: number) => {
    const [a, b] = size.filter((_, i) => i !== k)
    return Math.abs(a - b) // the smaller, the more alike the other two
  }
  const main = ([0, 1, 2] as const).reduce((best, k) => (alone(k) < alone(best) ? k : best))
  return { on: false, direction: bestDirection(size, main), position: 50, flip: false }
}
