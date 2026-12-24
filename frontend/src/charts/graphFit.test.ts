// The 3D Knowledge graph's camera for a drawing of any size (graphFit.ts): the nearest camera that shows every card
// whole, from the same direction; a view of the user moves only as far as it must; labels that cover another card.
import { describe, expect, it } from 'vitest'
import { type CameraView, type Reach, coverEachOther, fitView, focalOf, sameView, screenBoxes, shiftView, wholeInView } from './graphFit'

const O = { x: 0, y: 0, z: 0 }
const label = (card: string, x: number, y: number, half = 50): Reach => ({ card, x, y, z: 0, r: 0, drop: 4, px: { left: half, right: half, up: 0, down: 30 } })
const FRONT: CameraView = { camera: { x: 0, y: 0, z: 300 }, target: O }
const TILTED: CameraView = { camera: { x: 40, y: 52, z: 295 }, target: O }
const row = Array.from({ length: 9 }, (_, i) => [{ card: `c${i}`, x: (i - 4) * 40, y: -30, z: -i, r: 4 }, label(`c${i}`, (i - 4) * 40, -30)]).flat()

describe('graphFit', () => {
  it.each([[1480, 820], [900, 580], [700, 550], [380, 440]])('every card with its label is in a drawing of %i x %i px, as big as can be', (width, height) => {
    for (const from of [FRONT, TILTED]) {
      const size = { width, height }
      const found = fitView(row, from, size, { nearest: 1, pad: 24, centred: true })
      expect(wholeInView(row, found, size, 23)).toBe(true)
      const boxes = screenBoxes(row, found, size).map((box) => box!)
      const used = { left: Math.min(...boxes.map((b) => b.left)), right: Math.max(...boxes.map((b) => b.right)) }
      expect(used.left).toBeCloseTo(-(width / 2 - 24), -0.5)                                // the space is used, both sides
      expect(used.right).toBeCloseTo(width / 2 - 24, -0.5)
      const way = (view: CameraView) => ['x', 'y', 'z'].map((k) => (view.target[k as 'x'] - view.camera[k as 'x'])
        / Math.hypot(view.target.x - view.camera.x, view.target.y - view.camera.y, view.target.z - view.camera.z))
      way(found).forEach((one, i) => expect(one).toBeCloseTo(way(from)[i], 6))              // the same direction
    }
  })

  it('never nearer than asked; a view of the user moves aside only as far as it must', () => {
    const one = [{ card: 'a', x: 30, y: 0, z: 0, r: 4 }]
    const far = fitView(one, FRONT, { width: 800, height: 600 }, { nearest: 300, pad: 12, centred: false })
    expect(sameView(far, FRONT, 1e-9)).toBe(true)                                           // it was whole: nothing moves
    const edge = fitView([{ card: 'a', x: 200, y: 0, z: 0, r: 4 }], FRONT, { width: 600, height: 600 }, { nearest: 300, pad: 12, centred: false })
    expect(edge.camera.z).toBe(300)
    expect(edge.camera.x).toBeGreaterThan(0)
    expect(edge.camera.x).toBeLessThan(200)
  })

  it('shiftView keeps what is drawn where it is on the screen; labels that cover another card are found', () => {
    const at = (view: CameraView, width: number) => screenBoxes([{ card: 'a', x: 20, y: 5, z: 0, r: 0 }], view, { width, height: 600 })[0]!.left + width / 2
    expect(at(shiftView(FRONT, -100, 600), 800)).toBeCloseTo(at(FRONT, 1000), 6)
    const size = { width: 900, height: 600 }
    const k = focalOf(600) / 300                                                            // px per unit
    expect(coverEachOther([label('a', 0, 0), label('b', 105 / k, 0)], FRONT, size)).toBe(false)
    expect(coverEachOther([label('a', 0, 0), label('b', 90 / k, 0)], FRONT, size)).toBe(true)
    expect(coverEachOther([{ card: 'a', x: 0, y: 0, z: 0, r: 9 }, label('a', 0, 0)], FRONT, size)).toBe(false) // its own disc
  })
})
