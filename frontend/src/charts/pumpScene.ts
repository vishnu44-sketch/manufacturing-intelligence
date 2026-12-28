// 23-Dec: a whole pump in MeshViewer.tsx: a colour per part, one part picked out (the others see-through), the parts
// taken apart, which part a click hits, and where the arrow of the picked part points. Pieces that share a shape share
// its geometry. See-through parts: their depth is drawn first and then only their front surface, once - so nothing
// depends on the drawing order (no flicker while turning) and the picked part shows through one thin layer.
// 28-Dec: a pump cut open (cutView.ts, `cutBy`): what is cut away is not hit by a click and the arrow does not point at it.
import {
  BufferAttribute, BufferGeometry, Color, EdgesGeometry, Group, LineBasicMaterial, LineSegments, Matrix4, Mesh,
  MeshStandardMaterial, type PerspectiveCamera, Raycaster, Vector2, Vector3,
} from 'three'
import { type CutPiece, type CutView, keptHits, keptMiddle } from './cutView'
import { OUTLINE, PAINTED, smoothNormals } from './modelLook'
import type { PumpLayout, Triple } from './pumpLayout'

const FADED = 0.13 // how much of a see-through part is left
const FADED_EDGE = 0.1

interface Body { part: number; place: Matrix4; home: Vector3; apart: Vector3; group: Group; mesh: Mesh; depth: Mesh; lines: LineSegments }
/** A point on a piece, in the piece's own coordinates. */
export interface Aim { body: Body; point: Vector3 }
export interface Rect { left: number; top: number; right: number; bottom: number }

/** How far the camera stands (looking along `from` at the middle) so that a box fits the picture. */
export function boxDistance(size: Triple, from: Vector3, fov: number, aspect: number): number {
  const back = from.clone().normalize()
  const right = new Vector3(0, 0, 1).cross(back)
  if (right.lengthSq() < 1e-9) right.set(1, 0, 0)
  right.normalize()
  const up = back.clone().cross(right)
  const tan = Math.tan((fov / 2) * (Math.PI / 180))
  let distance = 1
  for (let i = 0; i < 8; i += 1) {
    const corner = new Vector3(...size.map((v, k) => (i & (1 << k) ? v / 2 : -v / 2)) as Triple)
    const across = Math.max(Math.abs(corner.dot(right)) / (tan * aspect), Math.abs(corner.dot(up)) / tan)
    distance = Math.max(distance, across + corner.dot(back))
  }
  return distance * 1.12
}

export function buildPump(layout: PumpLayout, colourOf: (part: number) => string) {
  const used = new Set(layout.pieces.map((p) => p.mesh))
  const shapes = layout.meshes.map((mesh, i) => {
    if (!used.has(i)) return null
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(mesh.vertices), 3))
    geometry.setIndex(new BufferAttribute(mesh.vertices.length / 3 < 65535 ? new Uint16Array(mesh.indices) : new Uint32Array(mesh.indices), 1))
    smoothNormals(geometry)
    return { geometry, edges: new EdgesGeometry(geometry, 28) }
  })
  const paints = new Map([...new Set(layout.pieces.map((p) => p.part))].map((part) => {
    const color = new Color(colourOf(part))
    return [part, {
      solid: new MeshStandardMaterial({ ...PAINTED, color }),
      faded: new MeshStandardMaterial({ ...PAINTED, color, transparent: true, opacity: FADED, depthWrite: false }),
    }]
  }))
  const depthOnly = new MeshStandardMaterial({ ...PAINTED, transparent: true, colorWrite: false })
  const line = new LineBasicMaterial({ transparent: true, opacity: OUTLINE, toneMapped: false })
  const fadedLine = new LineBasicMaterial({ transparent: true, opacity: FADED_EDGE, depthWrite: false, toneMapped: false })

  const root = new Group()
  const bodies = layout.pieces.map((piece): Body => {
    const shape = shapes[piece.mesh]!
    const [a, b, c, d, e, f, g, h, i, j, k, l] = piece.matrix
    const place = new Matrix4().set(a, b, c, d, e, f, g, h, i, j, k, l, 0, 0, 0, 1)
    const group = new Group()
    const mesh = new Mesh(shape.geometry, paints.get(piece.part)!.solid)
    const depth = new Mesh(shape.geometry, depthOnly)
    const lines = new LineSegments(shape.edges, line)
    for (const one of [mesh, depth, lines]) {
      one.matrixAutoUpdate = false
      one.matrix.copy(place)
      group.add(one)
    }
    depth.visible = false
    root.add(group)
    const home = new Vector3(...layout.centre).negate()
    return { part: piece.part, place, home, apart: new Vector3(...piece.apart).sub(new Vector3(...layout.apartCentre)), group, mesh, depth, lines }
  })
  const boxes = layout.pieces.map(({ box }) => Array.from({ length: 8 }, (_, i) =>
    new Vector3(...[0, 1, 2].map((k) => (i & (1 << k) ? box.max[k] : box.min[k])) as Triple)))

  let picked: Body[] = []
  let cut: Pick<CutView, 'keeps' | 'plane'> | null = null
  const ray = new Raycaster()
  const hits = (camera: PerspectiveCamera, x: number, y: number, list: Body[]) => {
    ray.setFromCamera(new Vector2(x, y), camera)
    return keptHits(ray.intersectObjects(list.map((b) => b.mesh), false), cut)
  }
  const onScreen = (point: Vector3, camera: PerspectiveCamera, width: number, height: number) => {
    const at = point.project(camera)
    return { x: ((at.x + 1) / 2) * width, y: ((1 - at.y) / 2) * height }
  }

  return {
    root,
    /** Every body as the cut view needs it. */
    pieces: bodies.map(({ mesh, depth, lines }): CutPiece => ({ mesh, also: [depth, lines] })),
    cutBy(next: Pick<CutView, 'keeps' | 'plane'>) { cut = next },
    /** Where the parts are: 0 = put together, 1 = apart. */
    share: 0,
    spread(k: number) {
      this.share = k
      for (const body of bodies) body.group.position.lerpVectors(body.home, body.apart, k)
      root.updateMatrixWorld(true)
    },
    select(part: number | null) {
      picked = bodies.filter((b) => b.part === part)
      for (const body of bodies) {
        const faded = picked.length > 0 && body.part !== part
        const paint = paints.get(body.part)!
        body.mesh.material = faded ? paint.faded : paint.solid
        body.lines.material = faded ? fadedLine : line
        body.depth.visible = faded
        // the picked part, then the depth of the others, their surface, their edges
        body.depth.renderOrder = 1
        body.mesh.renderOrder = faded ? 2 : 0
        body.lines.renderOrder = faded ? 3 : 0
      }
    },
    paint(edge: string) {
      line.color = new Color(edge)
      fadedLine.color = new Color(edge)
    },
    /** The part at a point of the picture (-1..1); the picked part wins, as it shows through the others. */
    partAt(camera: PerspectiveCamera, x: number, y: number): number | null {
      const hit = (picked.length ? hits(camera, x, y, picked)[0] : undefined) ?? hits(camera, x, y, bodies)[0]
      return bodies.find((b) => b.mesh === hit?.object)?.part ?? null
    },
    /** What the pump covers of the picture, in pixels. */
    covers(camera: PerspectiveCamera, width: number, height: number): Rect {
      const rect = { left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity }
      bodies.forEach((body, i) => {
        for (const corner of boxes[i]) {
          const { x, y } = onScreen(corner.clone().add(body.group.position), camera, width, height)
          rect.left = Math.min(rect.left, x)
          rect.right = Math.max(rect.right, x)
          rect.top = Math.min(rect.top, y)
          rect.bottom = Math.max(rect.bottom, y)
        }
      })
      return rect
    },
    /** A point on the picked part turned to the viewer, on its piece nearest to `label` (pixels); null when the cut has
     *  taken the part away. */
    aim(camera: PerspectiveCamera, width: number, height: number, label: { x: number; y: number }): Aim | null {
      const away = (at: { x: number; y: number }, to: { x: number; y: number }) => Math.hypot(at.x - to.x, at.y - to.y)
      const plane = cut?.plane() ?? null
      const near = picked.map((body) => {
        const box = boxes[bodies.indexOf(body)]
        const middle = box[0].clone().add(box[7]).multiplyScalar(0.5)
        return { body, at: onScreen(middle.clone().add(body.group.position), camera, width, height), middle }
      }).sort((a, b) => away(a.at, label) - away(b.at, label))
      let hidden: Aim | null = null // of a part cut open: a point that lies behind another side of it
      for (const { body, at, middle } of plane ? near : near.slice(0, 1)) {
        const place = body.mesh.matrixWorld
        const position = body.mesh.geometry.getAttribute('position')
        const index = body.mesh.geometry.getIndex()!
        const [a, b, c] = [new Vector3(), new Vector3(), new Vector3()]
        const found: { point: Vector3; score: number }[] = []
        for (let i = 0; i < index.count; i += 3) {
          a.fromBufferAttribute(position, index.getX(i)).applyMatrix4(place)
          b.fromBufferAttribute(position, index.getX(i + 1)).applyMatrix4(place)
          c.fromBufferAttribute(position, index.getX(i + 2)).applyMatrix4(place)
          const point = keptMiddle([a, b, c], plane)
          if (!point) continue
          const facing = b.sub(a).cross(c.sub(a)).normalize().dot(camera.position.clone().sub(point).normalize())
          // cut open, the inner sides are seen too
          if ((plane ? Math.abs(facing) : facing) > 0.25) found.push({ point, score: away(onScreen(point.clone(), camera, width, height), at) })
        }
        found.sort((x, y) => x.score - y.score)
        const local = place.clone().invert()
        for (const { point } of found.slice(0, 40)) { // the first one that is not behind another side of the part
          const on = point.clone().project(camera)
          const hit = hits(camera, on.x, on.y, picked)[0]
          if (hit && hit.point.distanceTo(point) < 0.01 * camera.position.length()) return { body, point: point.applyMatrix4(local) }
        }
        const point = found[0]?.point ?? (plane ? null : middle.clone().add(body.group.position))
        if (point) hidden ??= { body, point: point.clone().applyMatrix4(local) }
      }
      return hidden
    },
    whereIs(aim: Aim, camera: PerspectiveCamera, width: number, height: number) {
      return onScreen(aim.point.clone().applyMatrix4(aim.body.mesh.matrixWorld), camera, width, height)
    },
    dispose() {
      for (const shape of shapes) { shape?.geometry.dispose(); shape?.edges.dispose() }
      for (const paint of paints.values()) { paint.solid.dispose(); paint.faded.dispose() }
      for (const one of [depthOnly, line, fadedLine]) one.dispose()
    },
  }
}
