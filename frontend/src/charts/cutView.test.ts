// 28-Dec: the cut through the 3D model (cutView.ts, cutState.ts): where it starts, what is kept, which pieces get a
// filled cut face, picking, following moved / see-through pieces, and everything put back and freed at the end.
import {
  BoxGeometry, Group, LineBasicMaterial, LineSegments, type Material, Mesh, MeshBasicMaterial, MeshStandardMaterial,
  Raycaster, Scene, Vector3,
} from 'three'
import { describe, expect, it, vi } from 'vitest'
import { type CutState, cutAt, cutMiddles, partCut, pumpCut } from './cutState'
import { type CutPiece, createCutView, keptHits } from './cutView'
import type { PumpLayout, PumpPiece, Triple } from './pumpLayout'

const FRONT: CutState = { on: true, direction: 'front', position: 50, flip: false }
const fakeRenderer = (stencil = true) => ({
  localClippingEnabled: false, clearStencil: vi.fn(), getContext: () => ({ getContextAttributes: () => ({ stencil }) }),
}) as unknown as Parameters<typeof createCutView>[0]

/** Boxes of 20 x 20 x 20 at the given places, each in its own group like a pump's pieces. */
function model(places: Triple[], stencil = true) {
  const scene = new Scene()
  const line = new LineBasicMaterial()
  const pieces = places.map((at): CutPiece => {
    const group = new Group()
    const mesh = new Mesh(new BoxGeometry(20, 20, 20), new MeshStandardMaterial({ color: '#336699', side: 2 }))
    const lines = new LineSegments(mesh.geometry, line)
    group.position.set(...at)
    group.add(mesh, lines)
    scene.add(group)
    return { mesh, also: [lines] }
  })
  scene.updateMatrixWorld(true)
  const renderer = fakeRenderer(stencil)
  const fills = () => {
    const found: Mesh<never, MeshBasicMaterial>[] = []
    scene.traverse((o) => { if (o.name === 'cut') found.push(o as never) })
    const shown = found.filter((o) => o.visible)
    return { all: found, faces: shown.filter((o) => o.material.colorWrite), counts: shown.filter((o) => !o.material.colorWrite) }
  }
  return { scene, line, pieces, renderer, fills, cut: createCutView(renderer, scene, pieces) }
}

const piece = (part: number, min: Triple, max: Triple): PumpPiece => ({ part, mesh: 0, matrix: [], box: { min, max }, apart: [0, 0, 0] })
const layout = (axis: 0 | 1 | 2, size: Triple, pieces: PumpPiece[]): PumpLayout => ({
  meshes: [], pieces, axis, size, centre: [0, 0, 0], apartSize: [size[0], size[1] * 2, size[2]], apartCentre: [0, 0, 0],
})

describe('the start', () => {
  it('cuts a pump along its main axis, where the cut face is the largest', () => {
    const body = [piece(1, [-10, -10, -10], [10, 10, 10])]
    expect(pumpCut(layout(0, [500, 200, 200], body))).toEqual({ on: false, direction: 'front', position: 50, flip: false })
    expect(pumpCut(layout(2, [200, 200, 900], body)).direction).toBe('front')
    expect(pumpCut(layout(1, [200, 900, 200], body)).direction).toBe('side')
    expect(pumpCut(layout(2, [200, 400, 900], body)).direction).toBe('side')
  })

  it('goes through the shaft when it is not in the middle, and never starts near an edge', () => {
    const off = layout(0, [500, 200, 200], [piece(1, [-250, -50, -10], [250, -30, 10])])
    const { front, side, top } = cutMiddles(off)
    expect(cutAt(-100, 100, 'front', front)).toBeCloseTo(-40, -1)
    expect([side, top]).toEqual([50, 50])
    expect(cutAt(-200, 200, 'front', cutMiddles(off, true).front)).toBeCloseTo(-40, -1)
    expect(cutMiddles(layout(0, [500, 200, 200], [piece(1, [-250, -99, -10], [250, -90, 10])])).front).toBe(50)
  })

  it('cuts a round part through its centre line', () => {
    expect(partCut([200, 200, 20]).direction).toBe('front')
    expect(partCut([30, 300, 30]).direction).toBe('side')
    expect(partCut([20, 200, 200]).direction).toBe('front')
  })

  it('goes deeper from the side one looks from and never leaves an empty picture', () => {
    expect(cutAt(0, 100, 'front', 0)).toBeCloseTo(1)
    expect(cutAt(0, 100, 'front', 100)).toBeCloseTo(99)
    expect(cutAt(0, 100, 'top', 0)).toBeCloseTo(99)
    expect(cutAt(0, 100, 'side', 250)).toBeCloseTo(1)
  })
})

describe('the cut', () => {
  it('takes the near half away; the other side takes the far half', () => {
    const { cut } = model([[0, 0, 0]])
    const [near, far] = [new Vector3(0, -5, 0), new Vector3(0, 5, 0)]
    expect([cut.keeps(near), cut.keeps(far)]).toEqual([true, true]) // off
    cut.set(FRONT)
    expect([cut.keeps(near), cut.keeps(far)]).toEqual([false, true])
    cut.set({ ...FRONT, flip: true })
    expect([cut.keeps(near), cut.keeps(far)]).toEqual([true, false])
    cut.set({ ...FRONT, direction: 'top' })
    expect([cut.keeps(new Vector3(0, 0, 5)), cut.keeps(new Vector3(0, 0, -5))]).toEqual([false, true])
    cut.set({ ...FRONT, direction: 'side' })
    expect([cut.keeps(new Vector3(5, 0, 0)), cut.keeps(new Vector3(-5, 0, 0))]).toEqual([false, true])
  })

  it('fills only the pieces the plane goes through, darker than the part, in the plane', () => {
    const { cut, pieces, fills } = model([[0, 0, 0], [40, 0, 0], [0, 60, 0]])
    cut.set({ ...FRONT, position: 12 })
    const { faces, counts } = fills()
    expect([faces.length, counts.length]).toEqual([2, 2])
    const own = (pieces[0].mesh.material as MeshStandardMaterial).color
    expect(faces[0].material.color.b).toBeCloseTo(own.b * 0.8)
    expect(faces[0].material.map).not.toBe(faces[1].material.map) // hatched to different sides
    const normal = new Vector3(0, 0, 1).applyQuaternion(faces[0].quaternion)
    expect(Math.abs(normal.y)).toBeCloseTo(1)
    expect(faces[0].position.y).toBeCloseTo(cutAt(-10, 70, 'front', 12), 1)
    // each count comes just before its own face, on its own bit
    expect(counts.map((c) => c.renderOrder)).toEqual([10, 12])
    expect(faces.map((f) => f.renderOrder)).toEqual([11, 13])
    expect(faces.map((f) => f.material.stencilRef)).toEqual([1, 2])
    expect(counts.map((c) => c.material.stencilWriteMask)).toEqual([1, 2])
  })

  it('clears the stencil buffer once for every 8 faces and after the last', () => {
    const { cut, fills, renderer } = model(Array.from({ length: 10 }, (_, i): Triple => [i * 30, 0, 0]))
    cut.set(FRONT)
    for (const face of fills().faces) (face.onAfterRender as () => void)()
    expect(renderer.clearStencil).toHaveBeenCalledTimes(2)
  })

  it('a click never picks what is cut away', () => {
    const { cut, pieces } = model([[0, -40, 0], [0, 40, 0]])
    const ray = new Raycaster(new Vector3(0, -200, 0), new Vector3(0, 1, 0))
    const first = () => keptHits(ray.intersectObjects(pieces.map((p) => p.mesh), false), cut)[0]?.object
    expect(first()).toBe(pieces[0].mesh)
    cut.set(FRONT)
    expect(first()).toBe(pieces[1].mesh)
    expect(keptHits([{ point: new Vector3() }], null)).toHaveLength(1)
  })

  it('follows pieces that move, and parts that turn see-through', () => {
    const { cut, pieces, fills } = model([[0, 0, 0], [40, 0, 0]])
    cut.set(FRONT)
    pieces[1].mesh.parent!.position.y = 100
    const faded = new MeshStandardMaterial({ color: '#ff0000', transparent: true, opacity: 0.13 })
    pieces[0].mesh.material = faded
    cut.set({ ...FRONT, position: 5 })
    expect(faded.clippingPlanes).toHaveLength(1)
    const { faces, counts } = fills()
    expect(faces).toHaveLength(1)
    expect(faces[0].material.transparent && counts[0].material.transparent).toBe(true)
    expect(faces[0].material.opacity).toBeCloseTo(0.234)
    expect(1 < counts[0].renderOrder && counts[0].renderOrder < faces[0].renderOrder && faces[0].renderOrder < 2).toBe(true)
    pieces[0].mesh.parent!.position.y = 100
    cut.refresh()
    expect(fills().faces).toHaveLength(2)
  })

  it('off puts the materials back and frees everything; it can be cut again', () => {
    const { cut, scene, pieces, line, renderer, fills } = model([[0, 0, 0], [40, 0, 0]])
    const own = [] as Material['clippingPlanes']
    line.clippingPlanes = own
    const children = scene.children.length
    cut.set(FRONT)
    expect(renderer.localClippingEnabled).toBe(true)
    expect(line.clippingPlanes).toHaveLength(1)
    const freed = vi.fn()
    const { all } = fills()
    const things = new Set<{ addEventListener: (type: 'dispose', f: () => void) => void }>()
    for (const one of all) { things.add(one.material); if (one.material.map) { things.add(one.material.map); things.add(one.geometry) } }
    for (const one of things) one.addEventListener('dispose', freed)
    const model3d = vi.fn()
    pieces[0].mesh.geometry.addEventListener('dispose', model3d)
    cut.set({ ...FRONT, on: false })
    expect(freed).toHaveBeenCalledTimes(things.size)
    expect(model3d).not.toHaveBeenCalled() // the model's own shape stays
    expect(line.clippingPlanes).toBe(own)
    expect((pieces[0].mesh.material as Material).clippingPlanes).toBeNull()
    expect([scene.children.length, fills().all.length, renderer.localClippingEnabled]).toEqual([children, 0, false])
    cut.refresh()
    expect(fills().all).toHaveLength(0)
    cut.set(FRONT)
    expect(fills().faces).toHaveLength(2)
    cut.dispose()
    cut.dispose()
    expect(fills().all).toHaveLength(0)
  })

  it('without a stencil buffer it cuts but does not fill', () => {
    const { cut, pieces, fills } = model([[0, 0, 0]], false)
    cut.set(FRONT)
    expect(fills().all).toHaveLength(0)
    expect((pieces[0].mesh.material as Material).clippingPlanes).toHaveLength(1)
  })
})
