// 28-Dec: how the 3D model looks (MeshViewer.tsx, pumpScene.ts): metal and painted metal instead of flat plastic.
//   - the surfaces reflect a small photo studio (soft light panels in a grey room) that is drawn once in code when the
//     viewer opens - no picture is loaded; a browser that cannot do it gets plain lights;
//   - the tone mapping (Khronos "neutral") keeps the parts' own colours, so they match the dots in the parts list; the
//     PNG's paper and the outlines are not tone mapped;
//   - round surfaces shade without seams (smoothNormals).
// The materials are plain MeshStandardMaterial: clipping planes and the stencil buffer work on them.
import {
  AmbientLight, BackSide, BoxGeometry, BufferAttribute, type BufferGeometry, Color, DirectionalLight, DoubleSide, Mesh,
  type Material, MeshBasicMaterial, type MeshStandardMaterialParameters, NeutralToneMapping, type PerspectiveCamera,
  PMREMGenerator, Scene, SphereGeometry, type Texture, type WebGLRenderer,
} from 'three'

const BASE: MeshStandardMaterialParameters = { side: DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }
/** A single part: bare machined metal. */
export const METAL: MeshStandardMaterialParameters = { ...BASE, metalness: 0.8, roughness: 0.36 }
/** A part of a pump: metal in the part's own colour (less of a mirror, so the colour stays the list's). */
export const PAINTED: MeshStandardMaterialParameters = { ...BASE, metalness: 0.45, roughness: 0.34 }
/** How strong the outlines are. */
export const OUTLINE = 0.32

/** The studio the metal reflects, Z up: [colour (above 1 = a lamp), place, size]. */
const PANELS: [number, [number, number, number], [number, number, number]][] = [
  [9, [-5.5, -1, 7], [2, 9, 0.1]], // overhead, beside the middle: seen from the top the flat sides do not glare
  [9, [-8, -5, 1], [0.1, 2, 9]], // tall, left of the front
  [6, [8.5, -3, 2], [0.1, 1.4, 8]], // tall, right of the front
  [3, [2, 8.5, 3], [6, 0.1, 5]], // behind
]

/** The studio as a reflection map; null when this browser cannot make one. */
export function makeStudio(renderer: WebGLRenderer): { apply: (scene: Scene) => void; dispose: () => void } | null {
  const room = new Scene()
  const dome = new SphereGeometry(12, 32, 24)
  const at = dome.getAttribute('position')
  const shade = new Float32Array(at.count * 3)
  for (let i = 0; i < at.count; i += 1) {
    const high = at.getZ(i) / 12 // a darker floor, a light ceiling
    shade.fill(high < 0 ? 0.52 + 0.14 * high : 0.52 + 0.2 * high, i * 3, i * 3 + 3)
  }
  dome.setAttribute('color', new BufferAttribute(shade, 3))
  const wall = new MeshBasicMaterial({ vertexColors: true, side: BackSide })
  room.add(new Mesh(dome, wall))
  const box = new BoxGeometry(1, 1, 1)
  const lamps = PANELS.map(([power, place, size]) => {
    const lamp = new MeshBasicMaterial({ color: new Color(power, power, power) })
    const panel = new Mesh(box, lamp)
    panel.position.set(...place)
    panel.scale.set(...size)
    room.add(panel)
    return lamp
  })
  const check = renderer.debug?.checkShaderErrors
  let maker: PMREMGenerator | null = null
  try {
    renderer.debug.checkShaderErrors = false // Windows' driver writes harmless notes about three's own shaders
    maker = new PMREMGenerator(renderer)
    const map = maker.fromScene(room, 0.03, 0.1, 40)
    return { apply: (scene) => { scene.environment = map.texture }, dispose: () => map.dispose() }
  } catch {
    return null
  } finally {
    if (renderer.debug) renderer.debug.checkShaderErrors = check
    try { maker?.dispose() } catch { /* it was not made */ }
    for (const one of [dome, wall, box, ...lamps]) one.dispose()
  }
}

/** Sets the renderer's colours, the reflections and the lights; `restore` makes the reflections again (a lost context). */
export function lightModel(renderer: WebGLRenderer, scene: Scene, camera: PerspectiveCamera): { restore: () => void; dispose: () => void } {
  renderer.toneMapping = NeutralToneMapping
  const key = new DirectionalLight(0xffffff) // follows the camera: the side turned to the viewer is lit
  key.position.set(0.7, 1, 0.8) // well to the side: no glare on a flat face seen from the front
  camera.add(key, key.target) // both: the light comes from its side, not from the camera itself
  const plain = new AmbientLight(0xffffff, 1.6) // only without the studio
  scene.add(camera, plain)
  let studio: ReturnType<typeof makeStudio> = null
  const restore = () => { // an earlier map went with the lost context: there is nothing left to free
    studio = makeStudio(renderer)
    studio?.apply(scene)
    plain.visible = !studio
    key.intensity = studio ? 1.5 : 1.8
  }
  restore()
  return { restore, dispose: () => { studio?.dispose(); scene.environment = null } }
}

/** three keeps one small table (its "DFG_LUT" texture) for all renderers, and every renderer that used it stays tied to
 *  it: without this a closed viewer's canvas and page elements would never leave the memory. Call it before the materials
 *  are freed; a viewer that is still open just sends the table again. */
export function freeSharedTable(renderer: WebGLRenderer, materials: Material[]): void {
  for (const material of materials) {
    const { uniforms } = (renderer.properties?.get(material) ?? {}) as { uniforms?: { dfgLUT?: { value?: Texture | null } } }
    if (!uniforms?.dfgLUT?.value) continue
    uniforms.dfgLUT.value.dispose()
    return
  }
}

const CREASE = Math.cos((30 * Math.PI) / 180)

/** Normals for a STEP mesh, where every face of the solid has its own corners. Within a face they are smooth. Where two
 *  faces meet at less than 30 degrees (a cylinder in two halves, a rounding running into a flat side) both get the same
 *  normal, so no seam shows; a flat face keeps its own, so it stays evenly lit. Sharper edges stay sharp. The corners
 *  and triangles are not changed. */
export function smoothNormals(geometry: BufferGeometry): void {
  geometry.computeVertexNormals()
  const position = geometry.getAttribute('position').array
  const normal = geometry.getAttribute('normal').array
  const index = geometry.getIndex()!.array
  const count = position.length / 3
  // the faces of the solid: corners joined by triangles
  const face = Uint32Array.from({ length: count }, (_, i) => i)
  const root = (i: number) => {
    let at = i
    while (face[at] !== at) at = face[at] = face[face[at]]
    return at
  }
  for (let i = 0; i < index.length; i += 3) {
    const a = root(index[i])
    face[root(index[i + 1])] = a
    face[root(index[i + 2])] = a
  }
  const dot = (list: ArrayLike<number>, a: number, b: number) =>
    list[a * 3] * list[b * 3] + list[a * 3 + 1] * list[b * 3 + 1] + list[a * 3 + 2] * list[b * 3 + 2]
  const flat = new Uint8Array(count).fill(1) // by the face's root
  for (let i = 0; i < count; i += 1) if (dot(normal, i, root(i)) < 0.99999) flat[root(i)] = 0
  // corners at the same place, next to each other
  const order = Uint32Array.from({ length: count }, (_, i) => i).sort((a, b) =>
    position[a * 3] - position[b * 3] || position[a * 3 + 1] - position[b * 3 + 1] || position[a * 3 + 2] - position[b * 3 + 2])
  const same = (a: number, b: number) => [0, 1, 2].every((k) => position[a * 3 + k] === position[b * 3 + k])
  const next = Float32Array.from(normal)
  for (let from = 0, to = 0; from < count; from = to) {
    for (to = from + 1; to < count && same(order[from], order[to]);) to += 1
    if (to - from < 2) continue
    for (let i = from; i < to; i += 1) {
      const own = order[i]
      if (flat[root(own)]) continue
      const sum = [0, 0, 0]
      let best = CREASE // a flat neighbour wins, the closest one
      let level = -1
      for (let j = from; j < to; j += 1) {
        const other = order[j]
        const near = dot(normal, own, other)
        if (near < CREASE) continue
        if (flat[root(other)] && near >= best) { best = near; level = other }
        for (let k = 0; k < 3; k += 1) sum[k] += normal[other * 3 + k]
      }
      const [x, y, z] = level >= 0 ? [0, 1, 2].map((k) => normal[level * 3 + k]) : sum
      const long = Math.hypot(x, y, z) || 1
      next.set([x / long, y / long, z / long], own * 3)
    }
  }
  geometry.setAttribute('normal', new BufferAttribute(next, 3))
}
