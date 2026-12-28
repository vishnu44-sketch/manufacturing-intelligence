// 28-Dec: the 3D model cut open by a plane (MeshViewer.tsx), so the inside can be seen. The state is in cutState.ts.
//
// How the cut faces are filled: for every piece the plane goes through, the piece is drawn once into the stencil buffer
// only, each surface behind the plane flipping one bit. Where the count is odd the plane is inside the material: there
// (and only there) a flat square lying in the plane is painted in the part's colour, darker and hatched, the hatching of
// neighbouring parts leaning to different sides. It costs two extra draws per piece that is cut and none for the
// others; 8 pieces share a clear of the stencil buffer. Counting odd / even does not depend on which way the triangles
// are turned. A piece that is not closed has no fill (or a stray strip) just along the lines of sight through its gap;
// two bodies overlapping inside ONE piece leave the overlap unfilled. Without a stencil buffer there is no fill at all:
// the cut then shows the pieces' inner surfaces.
//
// Wiring (MeshViewer.tsx):
//   1. new WebGLRenderer({ ..., stencil: true })  - three's default is false;
//   2. after the model is in the scene:
//        const cut = createCutView(renderer, scene, pieces)
//      pieces = one { mesh, also } per body; a pump: { mesh: body.mesh, also: [body.depth, body.lines] } (buildPump must
//      give them out), a single part: { mesh, also: [its LineSegments] };
//   3. cut.set(state) when the parent's CutState changes, then render();
//   4. cut.refresh() before the next render() whenever pieces moved (every whole.spread), changed material
//      (whole.select, another look) or colour (paint). It does nothing while the cut is off;
//   5. picking: keptHits(ray.intersectObjects(...), cut) in pumpScene's hits(); aim() must also skip points where
//      !cut.keeps(point), and give null when nothing of the picked part is left. Aim again after cut.set();
//   6. cut.dispose() before the model's own dispose().
// The parent (CostPumpStage / DesignStage) holds the CutState: useState(() => pumpCut(layout)) or partCut(size), given to
// <CutControl> and to MeshViewer. The cut's helpers are in the scene while it is on: measure the model by its pieces, not
// with Box3.setFromObject(scene).
import {
  Box3, Color, DataTexture, DoubleSide, EqualStencilFunc, InvertStencilOp, KeepStencilOp, LinearFilter,
  LinearMipmapLinearFilter, type Material, Mesh, MeshBasicMaterial, type Object3D, Plane, PlaneGeometry, RepeatWrapping,
  type Scene, Vector3, type WebGLRenderer, ZeroStencilOp,
} from 'three'
import { CUT_AXIS, type CutState, FROM_LOW, cutAt } from './cutState'

/** One body: its surface, and what is drawn with it (its outline, its depth-only twin). */
export interface CutPiece { mesh: Mesh; also: Object3D[] }

export interface CutView {
  /** Cuts (or, with on: false, puts everything back and frees what was made). Render afterwards. */
  set: (state: CutState) => void
  /** The pieces moved or look different: the cut follows. */
  refresh: () => void
  /** Whether a point of the scene is still there (always, when the cut is off). */
  keeps: (point: Vector3) => boolean
  /** The cut's plane, its normal towards what is kept; null when the cut is off. */
  plane: () => Plane | null
  dispose: () => void
}

type Cutting = Pick<WebGLRenderer, 'localClippingEnabled' | 'clearStencil' | 'getContext'>
interface Clip { planes: Material['clippingPlanes'] }

const SHADE = 0.8 // of the part's colour (linear light)
const TILE = 32 // pixels of the hatching's tile
const BITS = 8

/** Hits of a raycast that are not cut away. */
export function keptHits<T extends { point: Vector3 }>(hits: T[], cut: Pick<CutView, 'keeps'> | null | undefined): T[] {
  return cut ? hits.filter((hit) => cut.keeps(hit.point)) : hits
}

/** The middle of what the plane leaves of a triangle; null when it is cut away. */
export function keptMiddle(corners: [Vector3, Vector3, Vector3], plane: Plane | null | undefined): Vector3 | null {
  const middle = new Vector3()
  let count = 0
  const add = (point: Vector3) => { middle.add(point); count += 1 }
  const side = corners.map((corner) => (plane ? plane.distanceToPoint(corner) : 1))
  corners.forEach((corner, i) => {
    const next = (i + 1) % 3
    if (side[i] >= 0) add(corner)
    if (side[i] * side[next] < 0) add(corner.clone().lerp(corners[next], side[i] / (side[i] - side[next])))
  })
  return count ? middle.divideScalar(count) : null
}

/** Slanted lines, a little darker than the face; `lean` 1 or -1. */
function hatching(lean: 1 | -1): DataTexture {
  const data = new Uint8Array(TILE * TILE * 4)
  for (let y = 0; y < TILE; y += 1) {
    for (let x = 0; x < TILE; x += 1) {
      const line = (((x + lean * y) % TILE) + TILE) % TILE < TILE / 6
      data.set([line ? 150 : 255, line ? 150 : 255, line ? 150 : 255, 255], (y * TILE + x) * 4)
    }
  }
  const texture = new DataTexture(data, TILE, TILE)
  texture.wrapS = texture.wrapT = RepeatWrapping
  texture.magFilter = LinearFilter
  texture.minFilter = LinearMipmapLinearFilter
  texture.generateMipmaps = true
  texture.anisotropy = 4
  texture.needsUpdate = true
  return texture
}

const materialsOf = (one: Object3D): Material[] => {
  const material = (one as Mesh).material as Material | Material[] | undefined
  return material ? [material].flat() : []
}

/** A piece's box where its parent puts it (its own turn and place already in it). */
function boxOf(mesh: Mesh): Box3 {
  const box = new Box3()
  const at = new Vector3()
  const position = mesh.geometry.getAttribute('position')
  if (mesh.matrixAutoUpdate) mesh.updateMatrix()
  for (let i = 0; i < position.count; i += 1) box.expandByPoint(at.fromBufferAttribute(position, i).applyMatrix4(mesh.matrix))
  return box
}

export function createCutView(renderer: Cutting, scene: Scene, pieces: CutPiece[]): CutView {
  const plane = new Plane()
  const planes = [plane]
  let state: CutState | null = null // null: off
  let made: ReturnType<typeof build> | null = null
  const before = new Map<Material, Clip>() // the materials as they were
  let clippingBefore = false

  const build = () => {
    const filled = !!renderer.getContext?.()?.getContextAttributes?.()?.stencil
    const boxes = pieces.map(({ mesh }) => boxOf(mesh))
    const square = new PlaneGeometry(1, 1)
    const hatches = filled ? [hatching(1), hatching(-1)] : []
    const parts = [...new Set(pieces.map(({ mesh }) => materialsOf(mesh)[0]))] // one paint per part
    const counters = new Map<string, MeshBasicMaterial>()
    /** Draws nothing but flips `bit` at every surface behind the plane. */
    const counter = (bit: number, transparent: boolean) => {
      const key = `${bit}${transparent}`
      let material = counters.get(key)
      if (!material) {
        material = new MeshBasicMaterial({
          side: DoubleSide, forceSinglePass: true, transparent, colorWrite: false, depthWrite: false, depthTest: false,
          clippingPlanes: planes, stencilWrite: true, stencilWriteMask: 1 << bit,
          stencilFail: KeepStencilOp, stencilZFail: InvertStencilOp, stencilZPass: InvertStencilOp,
        })
        counters.set(key, material)
      }
      return material
    }
    const fills = !filled ? [] : pieces.map(({ mesh }) => {
      const count = new Mesh(mesh.geometry, counter(0, false))
      count.matrixAutoUpdate = false
      const face = new Mesh(square, new MeshBasicMaterial({
        side: DoubleSide, forceSinglePass: true, toneMapped: false, map: hatches[Math.max(parts.indexOf(materialsOf(mesh)[0]), 0) % 2],
        stencilWrite: true, stencilFunc: EqualStencilFunc,
        stencilFail: ZeroStencilOp, stencilZFail: ZeroStencilOp, stencilZPass: ZeroStencilOp,
      }))
      for (const one of [count, face]) {
        one.name = 'cut'
        one.frustumCulled = false
        one.raycast = () => {} // never picked
      }
      ;(mesh.parent ?? scene).add(count)
      scene.add(face)
      return { count, face }
    })
    return {
      boxes, fills, counter, hatches, period: 0,
      free: () => {
        for (const { count, face } of fills) {
          count.removeFromParent()
          face.removeFromParent()
          face.material.dispose()
        }
        for (const one of [square, ...hatches, ...counters.values()]) one.dispose()
      },
    }
  }

  const clip = () => {
    for (const { mesh, also } of pieces) {
      for (const material of [mesh, ...also].flatMap(materialsOf)) {
        if (material.clippingPlanes === planes) continue
        before.set(material, { planes: material.clippingPlanes })
        material.clippingPlanes = planes
      }
    }
  }

  const refresh = () => {
    if (!state || !made) return
    clip()
    const boxes = made.boxes.map((box, i) => {
      const parent = pieces[i].mesh.parent
      parent?.updateWorldMatrix(true, false)
      return parent ? box.clone().applyMatrix4(parent.matrixWorld) : box
    })
    const whole = boxes.reduce((all, box) => all.union(box), new Box3())
    if (whole.isEmpty()) return
    const axis = CUT_AXIS[state.direction]
    const [low, high] = [whole.min.getComponent(axis), whole.max.getComponent(axis)]
    // a hair beside the round value: triangles' edges often lie exactly in a model's middle plane
    const at = cutAt(low, high, state.direction, state.position) + (high - low) * 0.00037
    const side = FROM_LOW[state.direction] !== state.flip ? 1 : -1 // the kept half
    plane.normal.set(0, 0, 0).setComponent(axis, side)
    plane.constant = -side * at

    const wide = whole.getSize(new Vector3()).length() * 1.05
    const middle = whole.getCenter(new Vector3()).setComponent(axis, at)
    made.period ||= wide / 40
    for (const hatch of made.hatches) hatch.repeat.setScalar(wide / made.period)

    // solid pieces first, with the other solid things; see-through ones after the depth of all of them (pumpScene: 1)
    // and before their surfaces (2)
    for (const seeThrough of [false, true]) {
      const row = made.fills.map((fill, i) => ({ ...fill, i })).filter(({ i }) => !!materialsOf(pieces[i].mesh)[0]?.transparent === seeThrough)
      const crossed = row.filter(({ i, count, face }) => {
        const there = pieces[i].mesh.visible && boxes[i].min.getComponent(axis) < at && boxes[i].max.getComponent(axis) > at
        count.visible = face.visible = there
        return there
      })
      crossed.forEach(({ i, count, face }, n) => {
        const { mesh } = pieces[i]
        const own = materialsOf(mesh)[0] as Material & { color?: Color }
        const bit = n % BITS
        if (mesh.matrixAutoUpdate) mesh.updateMatrix()
        count.matrix.copy(mesh.matrix)
        count.matrixWorldNeedsUpdate = true
        count.material = made!.counter(bit, seeThrough)
        count.renderOrder = seeThrough ? 1 + (2 * n + 1) / (2 * crossed.length + 2) : 10 + 2 * n
        face.renderOrder = seeThrough ? 1 + (2 * n + 2) / (2 * crossed.length + 2) : 11 + 2 * n
        face.position.copy(middle)
        face.rotation.set(axis === 1 ? Math.PI / 2 : 0, axis === 0 ? Math.PI / 2 : 0, 0)
        face.scale.set(wide, wide, 1)
        const paint = face.material
        if (own.color) paint.color.copy(own.color).multiplyScalar(SHADE)
        paint.opacity = seeThrough ? Math.min(own.opacity * 1.8, 1) : 1
        if (paint.transparent !== seeThrough) { paint.transparent = seeThrough; paint.needsUpdate = true }
        paint.stencilRef = paint.stencilFuncMask = paint.stencilWriteMask = 1 << bit
        const last = bit === BITS - 1 || n === crossed.length - 1
        face.onAfterRender = last ? () => renderer.clearStencil() : () => {}
      })
    }
  }

  const off = () => {
    if (!state) return
    state = null
    for (const [material, was] of before) material.clippingPlanes = was.planes
    before.clear()
    renderer.localClippingEnabled = clippingBefore
    made?.free()
    made = null
  }

  return {
    set: (next) => {
      if (!next.on) { off(); return }
      if (!state) {
        clippingBefore = renderer.localClippingEnabled
        renderer.localClippingEnabled = true
        made = build()
      }
      state = next
      refresh()
    },
    refresh,
    keeps: (point) => !state || plane.distanceToPoint(point) >= -1e-6,
    plane: () => (state ? plane : null),
    dispose: off,
  }
}
